/* AF5 RC4 -> native GFX100S 2.13 face task, before the factory list builder.
 * No R15 tracking19 pointers or private DMA jobs. The native eye task is the
 * sole caller of the Cinema eye stages. AF5 uses its own 40x40 heat network for
 * the asynchronous candidate check so it never enters a busy lens/eye task.
 * SPDX-License-Identifier: GPL-2.0-only
 */
#include "af5.h"
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
#define AT(T,a) (*(volatile T *)(a))
#define U8(a) AT(u8,a)
#define U16(a) AT(u16,a)
#define U32(a) AT(u32,a)
#define FACE_ON U8(0x01c982b7u)
#define EYE_ON U8(0x01c982b9u)
#define CANCEL U8(0x03adb9c0u)
#define POOL 0x03aba4bcu
#define FRAME U32(0x03ade068u)
#define TICK U32(0x0005c104u)
#define MAX_FACE 16
#define STRIDE 436u
static Af5 state;
static Face5 seen[MAX_FACE];
static u32 prev;
static int ax,ay;
static volatile u32 busy;
volatile u32 af26_stats[8]; /* passes, stock faces, rescued, invalid, reset, heat, lost, busy */
static void reset(void){
    ax=320; ay=240; af5_reset(&state,ax,ay); af26_stats[4]++;
}
static int check_eye(const u8 *p,Face5 b){
    Face5 proposal;
    int x=b.x+b.w/2, y=b.y+b.h/2;
    if(b.w<24 || b.w>120) return 0;
    /* The 40x40 network operates on state.bank. Both caller and callee
       finish using each proposal before a new window is sampled. */
    int q=af5_heat(&state,p,x,y,b.w,&proposal);
    af26_stats[5]++;
    if((q & 255)<120 || (q>>8)<92 ||
       __builtin_abs(proposal.x-b.x)*2>b.w || __builtin_abs(proposal.y-b.y)*2>b.h)return 0;
    return (q>>8)>=105 && (q&255)>=135 ? 2:1;
}
static int valid(Face5 b){
    return b.x>=0 && b.y>=0 && b.w>=24 && b.w<=320 && b.h>=24 && b.h<=320 &&
           b.x<=640-b.w && b.y<=480-b.h;
}
static int enabled(void){return FACE_ON==1 && EYE_ON && !CANCEL && !U8(0x01b08a24u);}
static int frame_ok(u32 pic){
    u32 slot=U8(0x028ed84fu);
    if(slot>1 || U8(0x03adedbcu)!=1 || pic<0x00100000u || pic>0x80000000u-640*480*2 ||
       (pic&3u) || pic!=FRAME) return 0;
    u32 info=0x03ad9d84u+slot*36;
    return U16(info+12)==639 && U16(info+14)==479;
}
static u32 half(u32 level){return U16(0x02876392u+2*level);}
static void process(u8 *raw){
    u32 now=TICK,pic=FRAME,n=raw[0];
    if(!enabled() || !frame_ok(pic) || n>MAX_FACE) {
        if(state.age) reset();
        af26_stats[3]++;return;
    }
    if(!ax || now-prev>60 || state.age>30000)reset();
    prev=now;
    af26_stats[0]++;
    for(u32 i=0;i<n;i++){
        u8 *row=raw+4+i*STRIDE;
        if(row[0]>=14){reset();return;}
        int w=(half(row[0])+32)>>6;
        Face5 f={U32(row+8)>>7,U16(row+12)>>7,w,w};
        if(!valid(f)){reset();return;}
        seen[i]=f;
    }
    if(n){
        af26_stats[1]++;
        /* Observe the leading native target. Never substitute another face
           while the factory list is populated. */
        int cx=seen[0].x+seen[0].w/2,cy=seen[0].y+seen[0].h/2;
        if(!state.locked || __builtin_abs(cx-ax)>12 || __builtin_abs(cy-ay)>12){
            ax=cx;ay=cy;
        }
    }else if(state.locked && state.miss>24){reset();}
    Face5 proposal;
    int kind=af5_step(&state,(const u8 *)pic,ax,ay,seen,n,0,check_eye,&proposal);
    if(n || !kind || !valid(proposal))return;
    int size=(proposal.w+proposal.h)*32;
    int k=0;
    for(int j=1;j<=11;j++)
        if(__builtin_abs((int)half(j)-size)<__builtin_abs((int)half(k)-size))k=j;
    int h=half(k),cx=(proposal.x*2+proposal.w)*64,cy=(proposal.y*2+proposal.h)*64;
    if(h<1536 || cx<h || cy<h || cx+h>640*128 || cy+h>480*128)return;
    if(raw[0] || !enabled() || !frame_ok(pic) || TICK-now>4){af26_stats[6]++;return;}
    /* Mirror pro_af_target.c's 2.13 raw layout for discrete levels.
       During free-scale tracking the camera requires a logarithmic code. */
    u32 code=0;
    if(U8(0x03adec32u)){
        if(h>2048){
            u32 e=31u-__builtin_clz((u32)h), m=(u32)h<<(15u-e), l=e-11u;
            for(int j=0;j<10;j++){m=m*m>>15;l=l<<1 | m>>16; m>>=m>>16;}
            code=(l*29992u+512u)>>10;
        }
    }
    volatile u32 *row=(volatile u32 *)(raw+4);
    for(u32 j=0;j<STRIDE/4;j++) row[j]=0;
    row[0]=k;row[1]=240;row[2]=cx-h;row[3]=cy-h;row[4]=code;
    __asm__ volatile("dmb ish":::"memory");
    raw[0]=1; af26_stats[2]++;
}
u32 af26_list(u8 *raw,u32 a,u32 b){
    if((u32)raw==POOL){
        if(!__atomic_exchange_n(&busy,1,__ATOMIC_ACQUIRE)){
            process(raw);
            __atomic_store_n(&busy,0,__ATOMIC_RELEASE);
        }else af26_stats[7]++;
    }
    return ((u32 (*)(u8 *,u32,u32))0x025aa684u)(raw,a,b);
}
