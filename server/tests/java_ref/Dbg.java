import java.nio.*; import java.nio.file.*;
public class Dbg { public static void main(String[] a) throws Exception {
  byte[] b = Files.readAllBytes(Paths.get(a[0])); int n=(b.length-44)/2; short[] s=new short[n];
  ByteBuffer bb=ByteBuffer.wrap(b,44,n*2).order(ByteOrder.LITTLE_ENDIAN); for(int i=0;i<n;i++) s[i]=bb.getShort();
  int[] st = FastText.findStart(s, n); System.out.println("start=" + (st==null?"null":st[0]+","+st[1]));
}}
