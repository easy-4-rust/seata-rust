import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.mysql.cj.jdbc.MysqlDataSource;
import io.seatarust.compat.mysql.JavaAtWriterAdmission;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.nio.file.StandardCopyOption;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.ZoneOffset;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import org.apache.seata.common.Constants;
import org.apache.seata.common.holder.ObjectHolder;
import org.apache.seata.config.ConfigurationFactory;
import org.apache.seata.core.context.RootContext;
import org.apache.seata.rm.RMClient;
import org.apache.seata.rm.datasource.ConnectionProxy;
import org.apache.seata.rm.datasource.DataSourceProxy;
import org.apache.seata.rm.datasource.undo.parser.JacksonUndoLogParser;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.util.StringUtils;

/** 原 Java RM 参与 Rust Launcher 的原 XID；不创建 Java Launcher，不代替原数据库执行器。 */
public final class JavaSameGlobalParticipant {
    private static final ObjectMapper JSON = new ObjectMapper();

    /** 参数为独占夹具目录；保存原 Java 阶段一，保持 RM 在线等待同一全局事务完成。 */
    public static void main(String[] args) throws Exception {
        Path work = Path.of(args[0]);
        JsonNode config = JSON.readTree(work.resolve("java-config.json").toFile());
        String endpoint = config.path("endpoint").asText();
        String xid = config.path("xid").asText();
        if (!StringUtils.hasText(xid)) { throw new IllegalStateException("Original XID required"); }
        ObjectHolder.INSTANCE.setObject(Constants.OBJECT_KEY_SPRING_CONFIGURABLE_ENVIRONMENT,
                new MockEnvironment().withProperty("seata.config.type", "file")
                        .withProperty("seata.config.file.name", "file").withProperty("seata.registry.type", "file"));
        System.setProperty("service.vgroupMapping.cross_lock", "default");
        System.setProperty("service.default.grouplist", endpoint);
        System.setProperty("transport.enableRmClientBatchSendRequest", "false");
        System.setProperty("client.undo.logSerialization", "jackson");
        System.setProperty("client.undo.compress.enable", "false");
        System.setProperty("client.rm.reportSuccessEnable", "true");
        if (!endpoint.equals(ConfigurationFactory.getInstance().getConfig("service.default.grouplist"))) {
            throw new IllegalStateException("Original TC endpoint differs");
        }
        JacksonUndoLogParser.setZoneOffset(ZoneOffset.UTC);
        RMClient.init("same-global-java", "cross_lock");
        MysqlDataSource direct = new MysqlDataSource();
        direct.setURL(config.path("resource").asText());direct.setUser("root");direct.setPassword(config.path("password").asText());
        direct.setUseSSL(false);direct.setAllowPublicKeyRetrieval(true);direct.setTinyInt1isBit(true);direct.setUseInformationSchema(true);
        direct.setServerTimezone("UTC");direct.setSessionVariables("time_zone='+00:00'");
        DataSourceProxy proxy = new DataSourceProxy(direct);
        if (!config.path("resource").asText().equals(proxy.getResourceId()) || !ConnectionProxy.IS_REPORT_SUCCESS_ENABLE) {
            throw new IllegalStateException("Original Java resource/report configuration differs");
        }
        Map<String,Object> phase = new LinkedHashMap<>();phase.put("xid",xid);phase.put("pid",ProcessHandle.current().pid());
        phase.put("resource",proxy.getResourceId());phase.put("report_success_enabled",true);phase.put("launcher",false);
        RootContext.bind(xid);
        try (ConnectionProxy connection = proxy.getConnection()) {
            connection.setAutoCommit(false);
            JavaAtWriterAdmission.verify(connection,UUID.fromString(config.path("server_uuid").asText()),config.path("schema").asText(),1);
            try {
                try (PreparedStatement statement=connection.prepareStatement("UPDATE same_global_records SET v=v+20 WHERE id=1")) {
                    if (statement.executeUpdate()!=1) { throw new IllegalStateException("Original Java update count differs"); }
                }
                if (config.path("mode").asText().equals("java_failure")) {
                    try (PreparedStatement statement=connection.prepareStatement("INSERT INTO same_global_records(id,v) VALUES(1,999)")) {
                        statement.executeUpdate();
                    }
                    throw new IllegalStateException("Actual duplicate must fail");
                }
                connection.commit();phase.put("outcome","committed");
            } catch (SQLException error) {
                if (!config.path("mode").asText().equals("java_failure") || error.getErrorCode()!=1062) { throw error; }
                connection.rollback();phase.put("outcome","local_rollback");phase.put("mysql_error",error.getErrorCode());
            }
        } finally { RootContext.unbind(); }
        try (Connection observer=direct.getConnection();PreparedStatement statement=observer.prepareStatement(
                "SELECT branch_id,rollback_info FROM undo_log WHERE xid=? AND branch_id<>? AND log_status=0")) {
            statement.setString(1,xid);statement.setLong(2,config.path("rust_branch_id").asLong());
            try (ResultSet rows=statement.executeQuery()) {
                if (config.path("mode").asText().equals("java_failure")) {
                    if (rows.next()) { throw new IllegalStateException("Rolled-back Java participant left Normal Undo"); }
                    phase.put("normal_undo",0);
                } else {
                    if (!rows.next()) { throw new IllegalStateException("Original Java branch/Undo absent"); }
                    phase.put("branch_id",rows.getLong(1));phase.put("normal_undo",1);
                    Files.write(work.resolve("java.undo.json"),rows.getBytes(2),StandardOpenOption.CREATE_NEW);
                    if (rows.next()) { throw new IllegalStateException("Unexpected Java branch count"); }
                }
            }
        }
        Files.write(work.resolve("java-phase.json.tmp"),JSON.writeValueAsBytes(phase),StandardOpenOption.CREATE_NEW);
        Files.move(work.resolve("java-phase.json.tmp"),work.resolve("java-phase.json"),StandardCopyOption.ATOMIC_MOVE);
        long deadline=System.nanoTime()+120_000_000_000L;
        while (!Files.exists(work.resolve("java-stop"))) {
            if (System.nanoTime()>deadline) { throw new IllegalStateException("Original global transaction observation missing"); }
            Thread.sleep(20);
        }
        System.exit(0);
    }
}
