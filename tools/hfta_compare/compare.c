// Run original HFTA YTWCore.dll and OpenYTWCore.dll on identical cases; write both patterns to CSV.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <ctype.h>
#include "ytw_addrs.h"
typedef int16_t ftn_i2;
typedef void (CALLCONV_ORIG *Y_o)(float*,float*,float*,float*,float*,float*,ftn_i2*,ftn_i2*,ftn_i2*,float*,float*,ftn_i2*);
typedef void (CALLCONV_NEW  *Y_n)(float*,float*,float*,float*,float*,float*,ftn_i2*,ftn_i2*,ftn_i2*,float*,float*,ftn_i2*);
static int load_pro(const char* fn, float* d, float* h) {
  FILE* f = fopen(fn, "r"); if (!f) return 0;
  memset(d,0,151*sizeof(float)); memset(h,0,151*sizeof(float));
  char buf[256]; int i=1; float fac=1.f;
  while (fgets(buf,sizeof buf,f)) {
    for(char* q=buf;*q;q++) if(*q==',') *q=' ';
    char* p=buf; while(*p&&isspace((unsigned char)*p))p++;
    if (!_strnicmp(p,"meters",6)) { fac=3.281f; continue; }
    float a,b; if (sscanf(p,"%f %f",&a,&b)==2) { if (i>148) break; d[i]=a*fac; h[i]=b*fac; i++; }
  }
  fclose(f); return i-1;
}
int main(int argc, char** argv) {
  const char* cases = argc>1?argv[1]:"cases.txt";
  const char* out   = argc>2?argv[2]:"results.csv";
  HMODULE mo = LoadLibraryA("YTWCore.dll"); if(!mo){fprintf(stderr,"cannot load YTWCore.dll (%lu)\n",GetLastError());return 1;}
  HMODULE mn = LoadLibraryA("OpenYTWCore.dll"); if(!mn){fprintf(stderr,"cannot load OpenYTWCore.dll (%lu)\n",GetLastError());return 1;}
  Y_o yo = (Y_o)get_fn_by_disasm_va(mo, VA_YTWCore1);
  Y_n yn = (Y_n)GetProcAddress(mn, "YTWCore1");
  if(!yo||!yn){fprintf(stderr,"cannot resolve YTWCore1\n");return 1;}
  FILE* fc=fopen(cases,"r"); FILE* fo=fopen(out,"w"); if(!fc||!fo){fprintf(stderr,"io error\n");return 1;}
  char line[1024]; int n=0;
  while (fgets(line,sizeof line,fc)) {
    char id[128], pro[512]; float freq,eps,sig,h[4]; int ak,dd,ph[4];
    if (sscanf(line,"%127s %511s %f %d %d %f %f %f %f %f %f %d %d %d %d",id,pro,&freq,&ak,&dd,&eps,&sig,&h[0],&h[1],&h[2],&h[3],&ph[0],&ph[1],&ph[2],&ph[3])!=15) continue;
    float d0[151],h0[151];
    if (!load_pro(pro,d0,h0)) { fprintf(stderr,"missing %s\n",pro); continue; }
    for (int e=0;e<2;e++) {
      float d[151],g[151],ha[4],f=freq,ep=eps,sg=sig,dbg=5.f,o[140]={0}; ftn_i2 a=(ftn_i2)ak,dis=(ftn_i2)dd,de=0,p[4];
      memcpy(d,d0,sizeof d); memcpy(g,h0,sizeof g);
      for(int k=0;k<4;k++){ha[k]=h[k];p[k]=(ftn_i2)ph[k];}
      if(e==0) yo(d,g,ha,&f,&ep,&sg,&a,&dis,&de,&dbg,o,p); else yn(d,g,ha,&f,&ep,&sg,&a,&dis,&de,&dbg,o,p);
      fprintf(fo,"%s,%s",id,e?"open":"hfta"); for(int k=0;k<140;k++) fprintf(fo,",%.4f",o[k]); fprintf(fo,"\n");
    }
    if(++n%50==0){printf("%d cases\n",n);fflush(stdout);}
  }
  fclose(fo); printf("done: %d cases -> %s\n",n,out); return 0;
}
