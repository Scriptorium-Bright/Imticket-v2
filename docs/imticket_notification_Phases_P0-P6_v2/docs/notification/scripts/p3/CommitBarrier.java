import com.sun.jdi.Bootstrap;
import com.sun.jdi.LongValue;
import com.sun.jdi.ObjectReference;
import com.sun.jdi.StringReference;
import com.sun.jdi.VMDisconnectedException;
import com.sun.jdi.connect.AttachingConnector;
import com.sun.jdi.event.BreakpointEvent;
import com.sun.jdi.request.EventRequest;

import java.nio.file.Files;
import java.nio.file.Path;

/** Leaves a specific test thread suspended until the harness kills the isolated app. */
class CommitBarrier {
    private static final String LISTENER =
            "org.example.ticket.notification.event.ReservationConfirmedEventListener";

    public static void main(String[] args) throws Exception {
        var output = Path.of(args[0]);
        String targetClass = args.length > 1 ? args[1] : LISTENER;
        String targetMethod = args.length > 2 ? args[2] : "onReservationConfirmed";
        AttachingConnector connector = Bootstrap.virtualMachineManager().attachingConnectors().stream()
                .filter(candidate -> candidate.name().equals("com.sun.jdi.SocketAttach"))
                .findFirst().orElseThrow();
        var address = connector.defaultArguments();
        address.get("hostname").setValue("127.0.0.1");
        address.get("port").setValue("35005");
        var vm = connector.attach(address);
        var location = vm.classesByName(targetClass).stream()
                .flatMap(type -> type.methodsByName(targetMethod).stream())
                .findFirst().orElseThrow().location();
        var entry = vm.eventRequestManager().createBreakpointRequest(location);
        entry.setSuspendPolicy(EventRequest.SUSPEND_EVENT_THREAD);
        entry.enable();
        Files.createFile(output.resolve("barrier.ready"));

        try {
            while (true) {
                var events = vm.eventQueue().remove();
                boolean held = false;
                for (var event : events) {
                    if (event instanceof BreakpointEvent method) {
                        var reservationEvent = (ObjectReference) method.thread().frame(0).getArgumentValues().getFirst();
                        var type = reservationEvent.referenceType();
                        var eventId = (StringReference) reservationEvent.getValue(type.fieldByName("eventId"));
                        var reservationField = type.fieldByName("reservationId");
                        String reservation = "null";
                        if (reservationField != null) {
                            var reservationId = (ObjectReference) reservationEvent.getValue(reservationField);
                            if (reservationId != null) {
                                var id = (LongValue) reservationId.getValue(reservationId.referenceType().fieldByName("value"));
                                reservation = String.valueOf(id.value());
                            }
                        }
                        var temporary = output.resolve("barrier.json.tmp");
                        Files.writeString(temporary, """
                                {"eventId":"%s","reservationId":%s,"atUnixMs":%d}
                                """.formatted(eventId.value(), reservation, System.currentTimeMillis()));
                        Files.move(temporary, output.resolve("barrier.json"));
                        held = true;
                        entry.disable();
                    }
                }
                if (!held) {
                    events.resume();
                }
            }
        } catch (VMDisconnectedException killed) {
            // The harness independently verifies the Docker exit status.
        }
    }
}
