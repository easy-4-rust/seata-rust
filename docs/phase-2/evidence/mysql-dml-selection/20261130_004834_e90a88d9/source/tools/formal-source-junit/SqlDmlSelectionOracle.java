import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.Statement;
import java.sql.Types;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Collections;
import org.apache.seata.sqlparser.ParametersHolder;
import java.util.Objects;
import org.apache.seata.common.Constants;
import org.apache.seata.common.holder.ObjectHolder;
import org.apache.seata.sqlparser.SQLRecognizer;
import org.apache.seata.sqlparser.WhereRecognizer;
import org.apache.seata.sqlparser.druid.DruidDelegatingSQLRecognizerFactory;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.util.StringUtils;

/** 原 Java Druid 选行及原 Connector/J 排序/限行写入对照，不替换原实现。 */
public final class SqlDmlSelectionOracle {
    /** 参数为正式矩阵与输出路径；连接仅来自运行器的自有数据库环境。 */
    public static void main(String[] args) throws Exception {
        String url = System.getenv("SEATA_SQLSELECT_JDBC_URL");
        String password = System.getenv("SEATA_SQLSELECT_JDBC_PASSWORD");
        if (!StringUtils.hasText(url) || Objects.isNull(password)) {
            throw new IllegalStateException("owned JDBC environment required");
        }
        ObjectHolder.INSTANCE.setObject(Constants.OBJECT_KEY_SPRING_CONFIGURABLE_ENVIRONMENT,
                new MockEnvironment().withProperty("seata.config.type", "file")
                        .withProperty("seata.config.file.name", "file").withProperty("seata.registry.type", "file"));
        ObjectMapper mapper = new ObjectMapper();
        JsonNode matrix = mapper.readTree(Files.readAllBytes(Path.of(args[0])));
        List<Map<String, Object>> results = new ArrayList<>();
        DruidDelegatingSQLRecognizerFactory factory = new DruidDelegatingSQLRecognizerFactory();
        try (Connection connection = DriverManager.getConnection(url, "root", password)) {
            List<Integer> defaultEscape = escapeProbe(connection);
            // Rust 基础契约明确固定该模式；不能把 Java 默认会话冒充同一 SQL 语义。
            try (Statement statement = connection.createStatement()) {
                statement.execute("SET SESSION sql_mode='STRICT_ALL_TABLES,NO_ENGINE_SUBSTITUTION,NO_BACKSLASH_ESCAPES'");
            }
            List<Integer> profileEscape = escapeProbe(connection);
            if (!defaultEscape.equals(List.of(1, 1)) || !profileEscape.equals(List.of(0, 1))) {
                throw new IllegalStateException("explicit default/profile escape boundary required");
            }
            reset(connection);
            String collation;
            try (Statement statement = connection.createStatement();
                    ResultSet rows = statement.executeQuery("SELECT COLLATION(note) FROM sql_matrix_records LIMIT 1")) {
                if (!rows.next()) { throw new IllegalStateException("fixture collation absent"); }
                collation = rows.getString(1);
            }
            connection.setAutoCommit(false);
            for (JsonNode row : matrix.path("accepted")) {
                String id = row.path("id").asText();
                if (!id.startsWith("selection_")) { continue; }
                List<SQLRecognizer> recognized = factory.create(row.path("sql").asText(), "mysql");
                if (recognized.size() != 1 || !(recognized.get(0) instanceof WhereRecognizer)) {
                    throw new IllegalStateException("original single WHERE recognizer required");
                }
                WhereRecognizer recognizer = (WhereRecognizer) recognized.get(0);
                List<Integer> selected = selectedKeys(connection, recognizer, row);
                if (!mapper.valueToTree(selected).equals(row.path("selected"))) { throw new IllegalStateException("original selected keys differ: " + id); }
                int affected = execute(connection, row);
                List<List<Object>> actual = rows(connection);
                if (!mapper.valueToTree(actual).equals(row.path("expected"))) {
                    throw new IllegalStateException("original JDBC result differs: " + id);
                }
                connection.rollback();
                if (!mapper.valueToTree(rows(connection)).equals(matrix.path("seed"))) {
                    throw new IllegalStateException("original rollback did not restore seed");
                }
                Map<String, Object> result = new LinkedHashMap<>();
                result.put("id", id); result.put("table", recognizer.getTableName());
                result.put("alias", recognizer.getTableAlias()); result.put("where", recognizer.getWhereCondition());
                result.put("selected", selected); result.put("order", recognizer.getOrderByCondition()); result.put("limit", recognizer.getLimitCondition());
                result.put("type", recognizer.getSQLType().toString()); result.put("affected", affected);
                result.put("rows", actual); result.put("rollback_restored", true);
                results.add(result);
            }
            int noMatch = 0;
            for (JsonNode row : matrix.path("no_match")) {
                if (execute(connection, row) != 0 || !mapper.valueToTree(rows(connection)).equals(matrix.path("seed"))) {
                    throw new IllegalStateException("original JDBC no-match differs");
                }
                connection.rollback();
                noMatch++;
            }
            if (results.size() != 16 || noMatch != 4) { throw new IllegalStateException("full DML selection matrix required"); }
            Map<String, Object> output = new LinkedHashMap<>();
            output.put("cases", results); output.put("no_match", noMatch); output.put("collation", collation);
            output.put("default_escape", defaultEscape); output.put("profile_escape", profileEscape);
            output.put("profile", "STRICT_ALL_TABLES,NO_ENGINE_SUBSTITUTION,NO_BACKSLASH_ESCAPES");
            Files.write(Path.of(args[1]), mapper.writeValueAsBytes(output));
        }
    }
    private static List<Integer> selectedKeys(Connection connection, WhereRecognizer recognizer, JsonNode row) throws Exception {
        Map<Integer, ArrayList<Object>> bindings = new LinkedHashMap<>();
        int position = 1;
        for (JsonNode value : row.path("params")) {
            Object bound = value.isNull() ? null : value.isIntegralNumber() ? value.asLong() : value.asText();
            bindings.put(position++, new ArrayList<>(Collections.singletonList(bound)));
        }
        ParametersHolder holder = () -> bindings;
        ArrayList<List<Object>> appenders = new ArrayList<>();
        String where = recognizer.getWhereCondition(holder, appenders);
        String order = recognizer.getOrderByCondition(holder, appenders);
        String limit = recognizer.getLimitCondition(holder, appenders);
        StringBuilder sql = new StringBuilder("SELECT id FROM ").append(recognizer.getTableName());
        String alias = recognizer.getTableAlias();
        if (StringUtils.hasText(alias)) { sql.append(" AS ").append(alias); }
        if (StringUtils.hasText(where)) { sql.append(" WHERE ").append(where); }
        if (StringUtils.hasText(order)) { sql.append(" ").append(order); }
        if (StringUtils.hasText(limit)) { sql.append(" ").append(limit); }
        sql.append(" FOR UPDATE");
        List<Integer> selected = new ArrayList<>();
        try (PreparedStatement statement = connection.prepareStatement(sql.toString())) {
            if (!appenders.isEmpty()) {
                int index = 1;
                for (Object value : appenders.get(0)) { statement.setObject(index++, value); }
            }
            try (ResultSet result = statement.executeQuery()) {
                while (result.next()) { selected.add(result.getInt(1)); }
            }
        }
        return selected;
    }
    private static List<Integer> escapeProbe(Connection connection) throws Exception {
        try (PreparedStatement statement = connection.prepareStatement("SELECT ? LIKE ?, ? LIKE ? ESCAPE '!'");) {
            statement.setString(1, "a_b"); statement.setString(2, "a\\_b");
            statement.setString(3, "a_b"); statement.setString(4, "a!_b");
            try (ResultSet rows = statement.executeQuery()) {
                if (!rows.next()) { throw new IllegalStateException("escape probe missing"); }
                return List.of(rows.getInt(1), rows.getInt(2));
            }
        }
    }
    private static void reset(Connection connection) throws Exception {
        try (Statement statement = connection.createStatement()) {
            statement.execute("DROP TABLE IF EXISTS sql_matrix_records");
            statement.execute("CREATE TABLE sql_matrix_records(id INT PRIMARY KEY,v INT NULL,note VARCHAR(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci NULL) ENGINE=InnoDB");
            statement.execute("INSERT INTO sql_matrix_records VALUES(1,12,'one'),(2,20,'two'),(3,NULL,NULL),(4,40,'four')");
        }
    }
    private static int execute(Connection connection, JsonNode row) throws Exception {
        try (PreparedStatement statement = connection.prepareStatement(row.path("sql").asText())) {
            int index = 1;
            for (JsonNode value : row.path("params")) {
                if (value.isNull()) { statement.setNull(index++, Types.VARCHAR); }
                else if (value.isIntegralNumber()) { statement.setLong(index++, value.asLong()); }
                else { statement.setString(index++, value.asText()); }
            }
            return statement.executeUpdate();
        }
    }
    private static List<List<Object>> rows(Connection connection) throws Exception {
        List<List<Object>> output = new ArrayList<>();
        try (Statement statement = connection.createStatement();
                ResultSet rows = statement.executeQuery("SELECT id,v,note FROM sql_matrix_records ORDER BY id")) {
            while (rows.next()) {
                List<Object> row = new ArrayList<>();
                row.add(rows.getInt(1)); row.add(rows.getObject(2)); row.add(rows.getString(3));
                output.add(row);
            }
        }
        return output;
    }
}
