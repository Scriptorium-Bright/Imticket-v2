import com.rabbitmq.client.ConnectionFactory;

import java.nio.charset.StandardCharsets;

class BrokerProbe {
    public static void main(String[] args) throws Exception {
        var factory = new ConnectionFactory();
        factory.setHost("127.0.0.1");
        factory.setPort(35672);
        factory.setUsername("imticket");
        factory.setPassword("imticket");
        try (var connection = factory.newConnection(); var channel = connection.createChannel()) {
            System.out.println(channel.queueDeclarePassive(args[0]).getMessageCount());
            if (args.length > 1) {
                var message = channel.basicGet(args[0], false);
                if (message != null) {
                    System.out.println(new String(message.getBody(), StandardCharsets.UTF_8));
                    channel.basicReject(message.getEnvelope().getDeliveryTag(), true);
                }
            }
        }
    }
}
