/* SPDX-License-Identifier: GPL-2.0-only
 * GFX Studio / CPU backend. Same integer highlight kernels and stamp
 * rasterizer as the camera. Workspaces belong to the calling thread. */
#include "render_optics.h"
#include "render_stamp.h"
#include <stdint.h>
#define API __declspec(dllexport)
#define CHUNK (1u<<24)

API unsigned lab_capacity(void){return sizeof(GfxpOptics);}
static inline uint8_t clip(int n){return n<0?0:n>255?255:(uint8_t)n;}
static inline int luma(const uint8_t *p){return (77*p[0]+150*p[1]+29*p[2]+128)>>8;}
static inline void to_422(const uint8_t *p, unsigned pair, uint8_t *t){
    const uint8_t *q = p+(pair ? 3:0);
    int r=p[0]+q[0], g=p[1]+q[1], b=p[2]+q[2];
    t[0]=luma(p); t[1]=luma(q);
    t[2]=clip(128+((128*b-43*r-85*g+256)>>9));
    t[3]=clip(128+((128*r-107*g-21*b+256)>>9));
}
static inline void pixel(uint8_t *p,int dy,int du,int dv){
    p[0]=clip((int)p[0]+dy+((359*dv+128)>>8));
    p[1]=clip((int)p[1]+dy-((88*du+183*dv+128)>>8));
    p[2]=clip((int)p[2]+dy+((454*du+128)>>8));
}

/* RGB buffer contains exactly w*h*3 bytes. The extra right-edge sample in
 * the packed intermediate is never copied back on odd-width images. */
API int lab_rgb(uint8_t *rgb, unsigned w, unsigned h, unsigned bytes, uint8_t *buf, unsigned count,
                GfxpOptics *state, unsigned r, unsigned b, unsigned date, unsigned style,
                unsigned opacity, unsigned *stats){
    unsigned fw=(w+1u)&~1u, pitch=fw*2u, total=pitch*h;
    if (!rgb || !buf || !stats || !state || !w || !h || w>12288u || h>9216u ||
        bytes != w*h*3u || count!=total || style>4 || !opacity || opacity>100 ||
        (style && !gfxp_stamp_ymd(date/10000,date/100%100,date%100)))return -1;
    stats[0]=stats[1]=stats[2]=0;
    if(!(r|b|style))return 1;
    if(gfxp_optics_begin(state,fw,h,pitch,GFXP_OPTICS_YYCBCR,r,b)!=1)return -2;
    for(unsigned row=0;row<h;row++){
        uint8_t *p=rgb+3u*row*w, *t=buf+pitch*row;
        for(unsigned x=0;x<w;x+=2u)
            to_422(p+3u*x,x+1u<w,t+x*2u);
    }
    for(unsigned off=0;off<total;off+=CHUNK){
        unsigned n=total-off<CHUNK?total-off:CHUNK;
        if(gfxp_optics_scan(state,buf+off,off,n)!=1)return -3;
    }
    int ok=gfxp_optics_finish(state);
    if(ok<0)return -4;
    stats[0]=ok;
    if(!ok && !style)return 1;
    for(unsigned off=0;off<total;off+=CHUNK){
        unsigned n=total-off<CHUNK?total-off:CHUNK;
        if(ok && gfxp_optics_apply(state,buf+off,off,n)!=1)return -5;
        if(style)stats[1]+=gfxp_stamp_block(buf+off,off,n,fw,h,pitch,GFXP_STAMP_YYCBCR,date,style,opacity);
    }
    stats[0] |= ((unsigned)state->changed)<<1;
    if(style&&!stats[1])return -6;
    /* Apply only the delta. Re-encoding the neutral source as 4:2:2
     * would introduce color errors even on an image with no highlights. */
    for(unsigned row=0;row<h;row++){
        uint8_t *p=rgb+3u*row*w,*t=buf+pitch*row;
        for(unsigned x=0;x<w;x+=2u){
            uint8_t old[4]; uint8_t *a=p+3u*x,*d=t+x*2u;
            to_422(a,x+1u<w,old);
            int m=d[0]-old[0],n=d[1]-old[1],u=d[2]-old[2],v=d[3]-old[3];
            if(m|n|u|v){
                pixel(a,m,u,v);
                if(x+1u<w)pixel(a+3,n,u,v);
                stats[2]++;
            }
        }
    }
    return 1;
}
