import java.io.*; import java.nio.*; import java.nio.file.*;
public class RefDecode {
  public static void main(String[] a) throws Exception {
    byte[] b = Files.readAllBytes(Paths.get(a[0]));
    int off = 44; int n = (b.length - off) / 2; short[] s = new short[n];
    ByteBuffer bb = ByteBuffer.wrap(b, off, n*2).order(ByteOrder.LITTLE_ENDIAN);
    for (int i=0;i<n;i++) s[i]=bb.getShort();
    FastText.Result r = FastText.decode(s, n, null);
    System.out.println("complete=" + r.complete + " total=" + r.total + " missing=[" + r.missing + "]");
    if (a.length > 1 && a[1].equals("bin")) {
      StringBuilder sb = new StringBuilder();
      for (int i=0;i<r.total;i++){ if (r.blocks[i]==null){sb.append("--");continue;} for(int v: r.blocks[i]) sb.append(String.format("%02d,",v)); }
      System.out.println("SYMS " + sb);
    } else {
      Files.write(Paths.get(a[0] + ".txt"), r.text.getBytes("UTF-8"));
    }
  }
}
