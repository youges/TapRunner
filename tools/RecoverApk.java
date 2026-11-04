import jadx.api.JadxArgs;
import jadx.api.JadxDecompiler;
import java.io.File;
import java.util.List;

/** Local-only JADX export. Output is analysis material, not a buildable project. */
public class RecoverApk {
    public static void main(String[] argv) throws Exception {
        if (argv.length != 2) {
            throw new IllegalArgumentException("Usage: RecoverApk.java <input.apk> <new-output-directory>");
        }
        File input = new File(argv[0]);
        File destination = new File(argv[1]);
        if (!input.isFile()) throw new IllegalArgumentException("APK not found: " + input);
        if (destination.exists()) throw new IllegalArgumentException("Output must be absent: " + destination);
        JadxArgs args = new JadxArgs();
        args.setInputFiles(List.of(input));
        args.setOutDir(destination);
        args.setThreadsCount(2);
        args.setClassFilter(name -> name.startsWith("cn.taprunner."));
        try (JadxDecompiler jadx = new JadxDecompiler(args)) {
            jadx.load();
            jadx.save();
            System.out.println("RECOVERY_ERRORS=" + jadx.getErrorsCount());
            System.out.println("RECOVERY_WARNINGS=" + jadx.getWarnsCount());
            jadx.printErrorsReport();
        }
    }
}

