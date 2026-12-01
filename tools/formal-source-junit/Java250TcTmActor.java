import java.nio.file.Path;
import java.util.Objects;
import org.apache.seata.common.Constants;
import org.apache.seata.common.holder.ObjectHolder;
import org.apache.seata.config.ConfigurationFactory;
import org.apache.seata.core.model.GlobalStatus;
import org.apache.seata.core.rpc.netty.TmNettyRemotingClient;
import org.apache.seata.tm.DefaultTransactionManager;
import org.springframework.mock.env.MockEnvironment;

/** 原版 2.5 DefaultTransactionManager 与原版 Netty 注册/编码/调用路径，分别验收两种合并配置。 */
public final class Java250TcTmActor {
    public static void main(String[] args) throws Exception {
        try { run(args); System.exit(0); }
        catch (Throwable error) { error.printStackTrace(); System.exit(1); }
    }
    private static void run(String[] args) throws Exception {
        Path material = Path.of(args[2]); Path output = Path.of(args[3]);
        JavaTcTlsBridge bridge = new JavaTcTlsBridge(args[0], Integer.parseInt(args[1]), material, output.resolve("wire"));
        TmNettyRemotingClient client = null;
        try {
            ObjectHolder.INSTANCE.setObject(Constants.OBJECT_KEY_SPRING_CONFIGURABLE_ENVIRONMENT,
                new MockEnvironment().withProperty("seata.config.type", "file").withProperty("seata.config.file.name", "file").withProperty("seata.registry.type", "file"));
            System.setProperty("service.vgroupMapping.interop", "default"); System.setProperty("service.default.grouplist", bridge.address());
            System.setProperty("transport.enableTmClientBatchSendRequest", args.length > 4 ? args[4] : "false");
            System.setProperty(org.apache.seata.common.ConfigurationKeys.RPC_TM_REQUEST_TIMEOUT, "3000");
            if (!bridge.address().equals(ConfigurationFactory.getInstance().getConfig("service.default.grouplist"))) throw new IllegalStateException("SDK endpoint differs");
            client = TmNettyRemotingClient.getInstance("java-sdk", "interop", "fixture-ak", "owned-fixture-signing-secret"); client.init();
            if (!"2.5.0".equals(org.apache.seata.core.protocol.Version.getCurrent())) throw new IllegalStateException("original SDK version differs");
            StringBuilder origins = new StringBuilder();
            for (Class<?> type : new Class<?>[] {DefaultTransactionManager.class, TmNettyRemotingClient.class, org.apache.seata.core.rpc.netty.v1.ProtocolEncoderV1.class, org.apache.seata.serializer.seata.SeataSerializer.class}) {
                origins.append(type.getName()).append("|").append(type.getProtectionDomain().getCodeSource().getLocation()).append("\n");
            }
            java.nio.file.Files.writeString(output.resolve("origins.txt"), origins);
            DefaultTransactionManager transactions = new DefaultTransactionManager();
            String committed = transactions.begin("java-sdk", "interop", "java-native-commit", 60000);
            if (Objects.isNull(committed) || transactions.commit(committed) != GlobalStatus.Committed || transactions.getStatus(committed) != GlobalStatus.Committed) throw new IllegalStateException("original TM commit failed");
            String rolledBack = transactions.begin("java-sdk", "interop", "java-native-rollback", 60000);
            if (Objects.isNull(rolledBack) || transactions.rollback(rolledBack) != GlobalStatus.Rollbacked || transactions.getStatus(rolledBack) != GlobalStatus.Rollbacked) throw new IllegalStateException("original TM rollback failed");
            if (committed.equals(rolledBack)) throw new IllegalStateException("XID reused");
            java.nio.file.Files.writeString(output.resolve("transactions.txt"), committed + "\n" + rolledBack + "\n");
            java.util.concurrent.ExecutorService callers = java.util.concurrent.Executors.newFixedThreadPool(8);
            java.util.concurrent.CyclicBarrier stage = new java.util.concurrent.CyclicBarrier(8);
            java.util.List<java.util.concurrent.Future<String>> results = new java.util.ArrayList<>();
            try {
                for (int index = 0; index < 8; index++) {
                    final int ordinal = index;
                    results.add(callers.submit(() -> {
                        stage.await(10, java.util.concurrent.TimeUnit.SECONDS);
                        String xid = transactions.begin("java-sdk", "interop", "java-concurrent-" + ordinal, 60000);
                        if (Objects.isNull(xid)) throw new IllegalStateException("concurrent begin missing XID");
                        stage.await(10, java.util.concurrent.TimeUnit.SECONDS);
                        GlobalStatus expected = ordinal % 2 == 0 ? GlobalStatus.Committed : GlobalStatus.Rollbacked;
                        GlobalStatus actual = ordinal % 2 == 0 ? transactions.commit(xid) : transactions.rollback(xid);
                        if (actual != expected) throw new IllegalStateException("concurrent decision mismatch");
                        stage.await(10, java.util.concurrent.TimeUnit.SECONDS);
                        if (transactions.getStatus(xid) != expected) throw new IllegalStateException("concurrent status mismatch");
                        return ordinal + "|" + xid + "|" + expected.name() + "\n";
                    }));
                }
                StringBuilder concurrent = new StringBuilder();
                java.util.Set<String> identities = new java.util.HashSet<>();
                identities.add(committed); identities.add(rolledBack);
                for (java.util.concurrent.Future<String> result : results) {
                    String row = result.get(30, java.util.concurrent.TimeUnit.SECONDS);
                    if (!identities.add(row.split("\\|")[1])) throw new IllegalStateException("concurrent XID reused");
                    concurrent.append(row);
                }
                java.nio.file.Files.writeString(output.resolve("concurrent.txt"), concurrent);
            } finally {
                callers.shutdownNow();
                if (!callers.awaitTermination(10, java.util.concurrent.TimeUnit.SECONDS)) throw new IllegalStateException("callers did not drain");
            }
            System.out.println("JAVA250_ORIGINAL_TM_COMMIT_ROLLBACK_STATUS_VERIFIED");
        } finally { try { if (Objects.nonNull(client)) client.destroy(); } finally { bridge.close(); } }
    }
}
