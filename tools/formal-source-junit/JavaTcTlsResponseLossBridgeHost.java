import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

/** 独立托管既有透明桥接器，只为其他语言 SDK 提供原字节回环到 mTLS 通道。 */
public final class JavaTcTlsResponseLossBridgeHost {
    /** 参数为 TC 地址、PKI 和自有输出目录；stdin 一行触发排空，不调用任何事务 API。 */
    public static void main(String[] args) throws Exception {
        Path output = Path.of(args[3]);
        try (JavaTcTlsResponseLossBridge bridge = new JavaTcTlsResponseLossBridge(args[0], Integer.parseInt(args[1]), Path.of(args[2]), output.resolve("wire"))) {
            Files.writeString(output.resolve("bridge-address.txt"), bridge.address());
            try (BufferedReader input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8))) {
                input.readLine();
            }
        }
    }
}
