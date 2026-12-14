import com.rabbitmq.client.AMQP;
import com.rabbitmq.client.ConnectionFactory;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.Map;
import java.util.TreeMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.locks.LockSupport;

class PublishEmails {
    public static void main(String[] args) throws Exception {
        int rate = Integer.parseInt(args[0]);
        int seconds = Integer.parseInt(args[1]);
        String prefix = args[2];
        long reservation = Long.parseLong(args[3]);
        long member = Long.parseLong(args[4]);
        Path release = Path.of(args[5]);
        String routingKey = args.length == 7 ? args[6] : "reservation.confirmed";
        if (rate <= 0 || seconds <= 0 || !prefix.matches("p2-[a-f0-9]{12}-")) {
            throw new IllegalArgumentException("Invalid publish settings");
        }

        var factory = new ConnectionFactory();
        factory.setHost("127.0.0.1");
        factory.setPort(35672);
        factory.setUsername("imticket");
        factory.setPassword(System.getenv("P2_RABBIT_PASSWORD"));
        factory.setAutomaticRecoveryEnabled(false);

        try (var connection = factory.newConnection("p2-independent-injector");
             var channel = connection.createChannel()) {
            channel.confirmSelect();
            var returned = new AtomicInteger();
            channel.addReturnListener(message -> returned.incrementAndGet());
            var properties = new AMQP.BasicProperties.Builder()
                    .contentType("application/json")
                    .headers(Map.of("__TypeId__", "org.example.ticket.notification.event.ReservationConfirmedEvent"))
                    .deliveryMode(2)
                    .build();
            Files.createFile(Path.of(release + ".ready"));
            long waitDeadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(30);
            while (!Files.exists(release) && System.nanoTime() < waitDeadline) {
                Thread.sleep(10);
            }
            if (!Files.exists(release)) {
                throw new IllegalStateException("k6 did not release injector");
            }
            long started = System.currentTimeMillis();
            long start = System.nanoTime();
            var publishCounts = new TreeMap<Long, Integer>();
            int total = rate * seconds;
            for (int index = 0; index < total; index++) {
                long target = start + index * 1_000_000_000L / rate;
                long remaining;
                while ((remaining = target - System.nanoTime()) > 0) {
                    LockSupport.parkNanos(remaining);
                }
                String payload = "{\"eventId\":\"" + prefix + index
                        + "\",\"eventType\":\"TEST_EMAIL\",\"eventVersion\":1,\"reservationId\":"
                        + reservation + ",\"memberId\":" + member
                        + ",\"occurredAt\":\"" + Instant.now() + "\"}";
                channel.basicPublish("notification.events", routingKey, true,
                        properties, payload.getBytes(StandardCharsets.UTF_8));
                long second = TimeUnit.NANOSECONDS.toSeconds(System.nanoTime() - start);
                publishCounts.merge(second, 1, Integer::sum);
            }
            long ended = System.currentTimeMillis();
            boolean confirmed = channel.waitForConfirms(15_000);
            String counts = publishCounts.toString().replaceAll("(\\d+)=", "\"$1\":");
            System.out.printf(
                    "{\"prefix\":\"%s\",\"targetPerSecond\":%d,\"targetSeconds\":%d,"
                    + "\"sent\":%d,\"startedMs\":%d,\"endedMs\":%d,\"confirmed\":%s,"
                    + "\"returned\":%d,\"publishedPerSecond\":%s}%n",
                    prefix, rate, seconds, total, started, ended, confirmed, returned.get(), counts);
            if (!confirmed || returned.get() != 0) {
                throw new IllegalStateException("Not all published events were confirmed and routed");
            }
        }
    }
}
