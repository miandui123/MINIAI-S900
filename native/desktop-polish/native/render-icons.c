/* Rasterize our original SVG folder icons with the desktop's own GTK loader. */
#include <gdk-pixbuf/gdk-pixbuf.h>
#include <stdio.h>
#include <stdlib.h>
int main(int argc,char **argv) {
 if(argc<2 || argc>40)return 1;
 GError *error=NULL;
 int width=80*(argc-1);
 GdkPixbuf *proof=gdk_pixbuf_new(GDK_COLORSPACE_RGB,TRUE,8,width,224);
 gdk_pixbuf_fill(proof,0xf2f5faff);
 for(int i=1;i<argc;i++){
  char src[90],dst[100];
  g_snprintf(src,sizeof(src),"%s.svg",argv[i]);
  g_snprintf(dst,sizeof(dst),"%s.png",argv[i]);
  GdkPixbuf *img=gdk_pixbuf_new_from_file_at_scale(src,256,256,TRUE,&error);
  if(!img){fprintf(stderr,"%s",error->message);return 2;}
  if(!gdk_pixbuf_save(img,dst,"png",&error,NULL))return 3;
  int sizes[3]={72,48,24};
  for(int k=0;k<3;k++){
   int n=sizes[k],x=80*(i-1)+(80-n)/2,y=k==0?8:k==1?100:172;
   gdk_pixbuf_composite(img,proof,x,y,n,n,x,y,n/256.,n/256.,GDK_INTERP_HYPER,255);
  }
  g_object_unref(img);
 }
 return gdk_pixbuf_save(proof,"proof.png","png",&error,NULL)?0:4;
}
