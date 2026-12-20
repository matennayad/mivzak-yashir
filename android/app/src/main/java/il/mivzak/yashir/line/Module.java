package il.mivzak.yashir.line;

import android.content.Context;
import android.content.pm.ApplicationInfo;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
import java.util.zip.ZipOutputStream;

/* loaded from: classes.dex */
/**
 * Optional system-level permission to hear the line side of the call (CAPTURE_AUDIO_OUTPUT), so the data
 * can be received silently. Taken from Maane Yashir 2.6 (il.kavshirim.ai.Module) with its own module id and
 * folder names, so it never touches Maane Yashir's module.
 */
public final class Module {
    static final String CAPTURE = "android.permission.CAPTURE_AUDIO_OUTPUT";
    static final String MODULE_DIR = "/data/adb/modules/mivzak_audio";
    static final String MODULE_ID = "mivzak_audio";
    static final String SYS_DIR = "/system/priv-app/MivzakYashir";

    private Module() {
    }

    public static String installModule(Context context) {
        File file = new File(context.getCacheDir(), "mivzak_module.zip");
        try {
            ZipOutputStream zipOutputStream = new ZipOutputStream(new FileOutputStream(file));
            try {
                put(zipOutputStream, "module.prop", "id=mivzak_audio\nname=Mivzak Yashir call audio\nversion=1\nversionCode=1\nauthor=mivzak\ndescription=Lets Mivzak Yashir receive its edition silently from the line call\n");
                put(zipOutputStream, "META-INF/com/google/android/updater-script", "#MAGISK\n");
                put(zipOutputStream, "META-INF/com/google/android/update-binary", "#!/sbin/sh\numask 022\nui_print() { echo \"$1\"; }\nOUTFD=$2\nZIPFILE=$3\nmount /data 2>/dev/null\n[ -f /data/adb/magisk/util_functions.sh ] || { ui_print 'Magisk too old'; exit 1; }\n. /data/adb/magisk/util_functions.sh\n[ $MAGISK_VER_CODE -lt 20400 ] && { ui_print 'Magisk too old'; exit 1; }\ninstall_module\nexit 0\n");
                put(zipOutputStream, "post-fs-data.sh", "MODDIR=${0%/*}\nif [ -f \"$MODDIR/booting\" ]; then\n  touch \"$MODDIR/disable\"; rm -f \"$MODDIR/booting\"\nelse\n  touch \"$MODDIR/booting\"\nfi\n");
                put(zipOutputStream, "service.sh", "MODDIR=${0%/*}\nuntil [ \"$(getprop sys.boot_completed)\" = \"1\" ]; do sleep 2; done\nsleep 30\nrm -f \"$MODDIR/booting\"\n");
                put(zipOutputStream, "system/etc/permissions/privapp-permissions-" + context.getPackageName() + ".xml", "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<permissions>\n    <privapp-permissions package=\"" + context.getPackageName() + "\">\n        <permission name=\"" + CAPTURE + "\"/>\n        <permission name=\"android.permission.MODIFY_AUDIO_ROUTING\"/>\n        <permission name=\"android.permission.MODIFY_PHONE_STATE\"/>\n    </privapp-permissions>\n</permissions>\n");
                zipOutputStream.putNextEntry(new ZipEntry("system/priv-app/MivzakYashir/MivzakYashir.apk"));
                FileInputStream fileInputStream = new FileInputStream(context.getApplicationInfo().sourceDir);
                try {
                    byte[] bArr = new byte[65536];
                    while (true) {
                        int read = fileInputStream.read(bArr);
                        if (read <= 0) {
                            break;
                        }
                        zipOutputStream.write(bArr, 0, read);
                    }
                    fileInputStream.close();
                    zipOutputStream.closeEntry();
                    zipOutputStream.close();
                    file.setReadable(true, false);
                    String run = Root.run("magisk --install-module " + file.getAbsolutePath() + " 2>&1; echo EXIT=$?");
                    if (run == null) {
                        return "אין הרשאת רוט";
                    }
                    boolean z = Root.run("ls -d /data/adb/modules/mivzak_audio /data/adb/modules_update/mivzak_audio 2>/dev/null | head -1 | grep .") != null;
                    if (run.contains("EXIT=0") && z) {
                        return "המודול הותקן. עכשיו הפעילו מחדש את הטלפון.";
                    }
                    String manualInstall = manualInstall(context, file);
                    if (manualInstall == null) {
                        return "המודול הותקן (בדרך הגיבוי). עכשיו הפעילו מחדש את הטלפון.";
                    }
                    return "ההתקנה לא הצליחה:\n" + (run.length() > 200 ? run.substring(run.length() - 200) : run).trim() + "\n" + manualInstall + (run.contains("Incomplete") ? "\n\nכנראה ההתקנה של Magisk עצמו לא הושלמה: פתחו את אפליקציית Magisk. אם היא מבקשת \"הגדרה נוספת\" (Additional setup) - אשרו, הטלפון יופעל מחדש, ואז נסו שוב." : "");
                } catch (Throwable th) {
                    try {
                        fileInputStream.close();
                    } catch (Throwable th2) {
                        th.addSuppressed(th2);
                    }
                    throw th;
                }
            } finally {
            }
        } catch (Exception e) {
            return "יצירת המודול נכשלה: " + e.getMessage();
        }
    }

    private static String manualInstall(Context context, File file) {
        File file2 = new File(context.getCacheDir(), "mivzak_stage");
        try {
            deleteTree(file2);
            ZipInputStream zipInputStream = new ZipInputStream(new FileInputStream(file));
            try {
                byte[] bArr = new byte[65536];
                while (true) {
                    ZipEntry nextEntry = zipInputStream.getNextEntry();
                    if (nextEntry == null) {
                        break;
                    }
                    if (!nextEntry.getName().startsWith("META-INF/") && !nextEntry.isDirectory()) {
                        File file3 = new File(file2, nextEntry.getName());
                        file3.getParentFile().mkdirs();
                        FileOutputStream fileOutputStream = new FileOutputStream(file3);
                        while (true) {
                            try {
                                int read = zipInputStream.read(bArr);
                                if (read <= 0) {
                                    break;
                                }
                                fileOutputStream.write(bArr, 0, read);
                            } catch (Throwable th) {
                                try {
                                    fileOutputStream.close();
                                } catch (Throwable th2) {
                                    th.addSuppressed(th2);
                                }
                                throw th;
                            }
                        }
                        fileOutputStream.close();
                    }
                }
                zipInputStream.close();
                String run = Root.run("[ -d /data/adb/modules ] || { echo NOMAGISK; exit 0; }; rm -rf /data/adb/modules_update/mivzak_audio && mkdir -p /data/adb/modules_update/mivzak_audio && cp -r " + file2.getAbsolutePath() + "/. /data/adb/modules_update/mivzak_audio/ && chown -R 0:0 /data/adb/modules_update/mivzak_audio && find /data/adb/modules_update/mivzak_audio -type d -exec chmod 755 {} + && find /data/adb/modules_update/mivzak_audio -type f -exec chmod 644 {} + && chmod 755 /data/adb/modules_update/mivzak_audio/*.sh && chcon -R u:object_r:system_file:s0 /data/adb/modules_update/mivzak_audio/system 2>/dev/null; mkdir -p " + MODULE_DIR + " && cp /data/adb/modules_update/mivzak_audio/module.prop " + MODULE_DIR + "/ && touch " + MODULE_DIR + "/update && echo MANUAL_OK");
                deleteTree(file2);
                if (run == null || !run.contains("MANUAL_OK")) {
                    return (run == null || !run.contains("NOMAGISK")) ? "דרך הגיבוי נכשלה." : "לא נמצאה תיקיית המודולים של Magisk.";
                }
                return null;
            } finally {
            }
        } catch (Exception e) {
            return "דרך הגיבוי נכשלה: " + e.getMessage();
        }
    }

    private static void deleteTree(File file) {
        File[] listFiles = file.listFiles();
        if (listFiles != null) {
            for (File file2 : listFiles) {
                deleteTree(file2);
            }
        }
        file.delete();
    }

    private static void put(ZipOutputStream zipOutputStream, String str, String str2) throws Exception {
        zipOutputStream.putNextEntry(new ZipEntry(str));
        zipOutputStream.write(str2.getBytes(StandardCharsets.UTF_8));
        zipOutputStream.closeEntry();
    }

    public static String sysPermFile(Context context) {
        return "/system/etc/permissions/privapp-permissions-" + context.getPackageName() + ".xml";
    }

    public static String installSystem(Context context) {
        String str = context.getApplicationInfo().sourceDir;
        String sysPermFile = sysPermFile(context);
        String str2 = "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<permissions>\n    <privapp-permissions package=\"" + context.getPackageName() + "\">\n        <permission name=\"" + CAPTURE + "\"/>\n        <permission name=\"android.permission.MODIFY_AUDIO_ROUTING\"/>\n        <permission name=\"android.permission.MODIFY_PHONE_STATE\"/>\n    </privapp-permissions>\n</permissions>\n";
        File file = new File(context.getCacheDir(), "mivzak_perm.xml");
        try {
            FileOutputStream fileOutputStream = new FileOutputStream(file);
            try {
                fileOutputStream.write(str2.getBytes(StandardCharsets.UTF_8));
                fileOutputStream.close();
                file.setReadable(true, false);
                String run = Root.run("mount -o rw,remount / 2>/dev/null; mount -o rw,remount /system 2>/dev/null; touch /system/priv-app/.mivzak_test 2>/dev/null && rm -f /system/priv-app/.mivzak_test && echo WRITABLE; true");
                if (run == null) {
                    return "אין הרשאת רוט";
                }
                if (!run.contains("WRITABLE")) {
                    return "אי אפשר לכתוב לתיקיית המערכת בטלפון הזה - לא שיניתי כלום.\nבטלפון כזה צריך את המודול (התקנת מודול).";
                }
                String run2 = Root.run("mkdir -p /system/priv-app/MivzakYashir && cp " + str + " " + SYS_DIR + "/MivzakYashir.apk && cp " + file.getAbsolutePath() + " " + sysPermFile + " && chown -R 0:0 " + SYS_DIR + " " + sysPermFile + " && chmod 755 " + SYS_DIR + " && chmod 644 " + SYS_DIR + "/MivzakYashir.apk " + sysPermFile + " && chcon -R u:object_r:system_file:s0 " + SYS_DIR + " " + sysPermFile + " 2>/dev/null; sync; [ -s " + SYS_DIR + "/MivzakYashir.apk ] && [ -s " + sysPermFile + " ] && echo SYS_OK");
                file.delete();
                Root.run("mount -o ro,remount / 2>/dev/null; mount -o ro,remount /system 2>/dev/null; true");
                if (run2 != null && run2.contains("SYS_OK")) {
                    return "הותקן למערכת. עכשיו הפעילו מחדש את הטלפון.\nאחרי ההפעלה, בשורה \"אפליקציית מערכת\" צריך להופיע ✓.";
                }
                removeSystem(context);
                return "ההעתקה למערכת נכשלה - ביטלתי את מה שהועתק.";
            } finally {
            }
        } catch (Exception e) {
            return "שגיאה: " + e.getMessage();
        }
    }

    public static String removeSystem(Context context) {
        String run = Root.run("mount -o rw,remount / 2>/dev/null; mount -o rw,remount /system 2>/dev/null; rm -rf /system/priv-app/MivzakYashir " + sysPermFile(context) + "; sync; mount -o ro,remount / 2>/dev/null; mount -o ro,remount /system 2>/dev/null; [ -e " + SYS_DIR + " ] || echo GONE");
        return (run == null || !run.contains("GONE")) ? "ההסרה נכשלה" : "הוסר מהמערכת. הפעילו מחדש את הטלפון.";
    }

    public static String removeModule() {
        String run = Root.run("[ -d /data/adb/modules/mivzak_audio ] && touch /data/adb/modules/mivzak_audio/remove && echo OK");
        return (run == null || !run.contains("OK")) ? "המודול לא נמצא" : "המודול יוסר בהפעלה הבאה של הטלפון";
    }

    public static void reboot() {
        Root.run("svc power reboot || reboot");
    }

    public static boolean granted(Context context, String str) {
        return context.checkSelfPermission(str) == 0;
    }

    public static boolean canHear(Context context) {
        return granted(context, CAPTURE);
    }

    public static final class State {
        public boolean disabled;
        public boolean hear;
        public boolean installed;
        public boolean pendingReboot;
        public boolean removing;
        public boolean root;
        public boolean system;

        State() {
        }
    }

    public static State state(Context context) {
        State state = new State();
        String run = Root.run("ls -d /data/adb/modules/mivzak_audio /data/adb/modules_update/mivzak_audio 2>/dev/null; ls /data/adb/modules/mivzak_audio/remove /data/adb/modules/mivzak_audio/disable 2>/dev/null; true");
        state.root = run != null;
        if (run != null) {
            state.installed = run.contains(MODULE_DIR);
            state.pendingReboot = run.contains("modules_update");
            state.disabled = run.contains("/data/adb/modules/mivzak_audio/disable");
            state.removing = run.contains("/data/adb/modules/mivzak_audio/remove");
        }
        ApplicationInfo applicationInfo = context.getApplicationInfo();
        state.system = ((applicationInfo.flags & 1) == 0 && (applicationInfo.flags & 128) == 0) ? false : true;
        state.hear = canHear(context);
        return state;
    }

    public static String status(Context context) {
        String str;
        StringBuilder sb = new StringBuilder();
        String run = Root.run("ls -d /data/adb/modules/mivzak_audio 2>/dev/null; ls /data/adb/modules/mivzak_audio/remove /data/adb/modules/mivzak_audio/disable 2>/dev/null; true");
        boolean z = run != null && run.contains(MODULE_DIR);
        sb.append("רוט: ").append(run == null ? "אין ✗" : "יש ✓").append('\n');
        StringBuilder append = sb.append("מודול: ");
        if (!z) {
            str = "לא מותקן";
        } else if (run.contains("remove")) {
            str = "מסומן להסרה";
        } else {
            str = run.contains("disable") ? "כבוי" : "מותקן ✓";
        }
        append.append(str).append('\n');
        ApplicationInfo applicationInfo = context.getApplicationInfo();
        sb.append("אפליקציית מערכת: ").append(((applicationInfo.flags & 1) == 0 && (applicationInfo.flags & 128) == 0) ? false : true ? "כן ✓" : "לא").append('\n');
        sb.append("שמיעת השיחה (לתשובה בטקסט): ").append(canHear(context) ? "יש ✓" : "אין ✗");
        return sb.toString();
    }
}
