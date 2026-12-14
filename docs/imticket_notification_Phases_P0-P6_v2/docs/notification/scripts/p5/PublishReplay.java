import com.rabbitmq.client.AMQP;
import com.rabbitmq.client.ConnectionFactory;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;

class PublishReplay {
    public static void main(String[] args) throws Exception {
        var factory = new ConnectionFactory();
        factory.setHost("127.0.0.1");
        factory.setPort(35672);
        factory.setUsername("imticket");
        factory.setPassword("imticket");
        try (var connection = factory.newConnection(); var channel = connection.createChannel()) {
            channel.confirmSelect();
            var header = new AMQP.BasicProperties.Builder()
                    .headers(Map.of("__TypeId__", "org.example.ticket.notification.event." + args[2]))
                    .contentType("application/json")
                    .deliveryMode(2)
                    .build();
            channel.basicPublish(args[0], args[1], header, Files.readAllBytes(Path.of(args[3])));
            channel.waitForConfirmsOrDie(5000);
        }
    }
}
