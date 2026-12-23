import java.io.*; import java.nio.*; import java.nio.file.*; import il.mivzak.yashir.line.*;
public class W { public static void main(String[] a) throws Exception {
  BufferedReader in=new BufferedReader(new InputStreamReader(System.in)); String l; FastText.Result cur=null;
  while((l=in.readLine())!=null){ String[] p=l.split(" ");
    if(p[0].equals("reset")){cur=null;System.out.println("ok");}
    else if(p[0].equals("dec")){ byte[] b=Files.readAllBytes(Paths.get(p[1])); int n=b.length/2; short[] s=new short[n];
      ByteBuffer.wrap(b).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().get(s);
      FastText.Result r=FastText.decode(s,n,null); if(r.blocks!=null) cur=FastText.Result.merge(cur,r);
      int h=0; if(cur!=null) for(int[] x:cur.blocks) if(x!=null) h++;
      StringBuilder hx=new StringBuilder(); if(cur!=null&&cur.complete) for(byte q:cur.bytes()) hx.append(String.format("%02x",q));
      System.out.println(h+" "+(cur==null?0:cur.total)+" "+(cur!=null&&cur.complete)+" ["+(cur==null?"":cur.missing)+"] "+hx+"."); }
    else { long[] v=new long[10]; for(int i=1;i<p.length;i++) v[i]=Long.parseLong(p[i]);
      System.out.println(ReceivePolicy.INSTANCE.next(v[1],v[2],v[3],v[4]==1,v[5],v[6],(int)v[7],(int)v[8],(int)v[9])); }
    System.out.flush(); } } }
