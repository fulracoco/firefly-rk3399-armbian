// GDEY075Z08 / UC8179, Firefly RK3399 42-pin header. GPIO v2, mode 0.
#include <linux/gpio.h>
#include <linux/spi/spidev.h>
static int spi=-1;
#include <sys/ioctl.h>
#include <fcntl.h>
#include <unistd.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <time.h>
#include <errno.h>
enum {CS=0, CLK, MOSI, BUSY, RST, DC};
static const int pins[]={27,28,30,29,13,15},offset[]={10,9,8,7,24,26};
static int fd[6],mock,cycles;
static uint8_t bw[48000],red[48000];
static void fail(const char *s){perror(s);exit(1);}
static void delay(int ms){if(!mock)usleep(ms*1000);}
static void set(int i,int v){
 if(mock)return;
 struct gpio_v2_line_values bits={.mask=1,.bits=v};
 if(ioctl(fd[i],GPIO_V2_LINE_SET_VALUES_IOCTL,&bits)<0)fail("GPIO write");
}
static int busy(void){
 struct gpio_v2_line_values bits={.mask=1};
 if(ioctl(fd[BUSY],GPIO_V2_LINE_GET_VALUES_IOCTL,&bits)<0)fail("BUSY read");
 return !(bits.bits&1);
}
static double now(void){
 struct timespec ts;
 clock_gettime(CLOCK_MONOTONIC,&ts);
 return ts.tv_sec+ts.tv_nsec*1e-9;
}
static int classify(double elapsed,int low,int seen,int require_edge){
 if(!low&&seen&&elapsed>=0.1)return 1;
 if(!low&&!require_edge&&elapsed>=0.1)return 1;
 if(elapsed>=60)return -1;
 return 0;
}
static int watch_line(void){
 double start=now();
 int prev=-1,changes=0;
 do{
  int low=busy();
  if(low!=prev){
   printf("BUSY %.3fs %s\n",now()-start,low?"LOW":"HIGH");
   if(prev!=-1)changes++;
   prev=low;
  }
  delay(5);
 }while(now()-start<5);
 printf("Transitions in 5 s: %d\n",changes);
 return 0;
}
static int wait_ready(const char *stage,int edge){
 if(mock)return 1;
 double t=now();
 int seen=0,prev=-1;
 for(;;){
  int low=busy();
  double dt=now()-t;
  if(low!=prev){
   printf("%s %.3fs BUSY=%s\n",stage,dt,low?"LOW":"HIGH");
   prev=low;
  }
  if(low)seen=1;
  if(edge==2&&!seen&&dt>2){
   fprintf(stderr,"No power-on response; frame withheld.\n");
   return 0;
  }
  int result=classify(dt,low,seen,edge);
  if(result>0){
   if(edge==1&&dt<1){
    fprintf(stderr,"Refresh pulse too short, waiting for a valid cycle.\n");
    seen=0;
   }else return 1;
  }
  if(result<0){
   fprintf(stderr,"%s timeout after 60s: BUSY %s\n",stage,low?"stuck LOW":"no valid LOW to HIGH cycle");
   return 0;
  }
  delay(5);
 }
}
static void tx(int dc,const uint8_t *buf,size_t len){
 if(spi>=0){
  set(DC,dc);
  set(CS,0);
  while(len){
   size_t n=len>4096?4096:len;
   ssize_t sent=write(spi,buf,n);
   if(sent<0&&errno==EINTR)continue;
   if(sent!=(ssize_t)n){
    set(CS,1);
    if(sent>=0)errno=EIO;
    fail("SPI1 write");
   }
   len-=n;
   buf+=n;
  }
  set(CS,1);
  return;
 }
 set(DC,dc);set(CS,0);
 for(size_t i=0;i<len;i++)for(int j=7;j>=0;j--){
  set(MOSI,(buf[i]>>j)&1);set(CLK,1);set(CLK,0);cycles++;
 }
 set(CS,1);
}
#define SEND(dc,...) tx(dc,(uint8_t[]){__VA_ARGS__},sizeof((uint8_t[]){__VA_ARGS__}))
#define CMD(x) SEND(0,x)
#define DATA(...) SEND(1,__VA_ARGS__)
static int refresh(void){
    set(CS,1);
    if (spi < 0) set(CLK,0);
    set(DC,1);set(RST,1);delay(100);
 set(RST,0);delay(20);set(RST,1);delay(200);
 if(!wait_ready("reset",0))return 1;
 CMD(1);DATA(7,7,63,63);
 CMD(6);DATA(0x17,0x17,0x28,0x17);
 CMD(0);DATA(15);
 CMD(0x61);DATA(3,32,1,224);
 CMD(0x15);DATA(0);
 CMD(0x50);DATA(0x13,7);
 CMD(0x60);DATA(0x22);
 CMD(4);
 if(!wait_ready("power on",2))return 3;
 double start_tx=now();
 for(int i=0;i<2;i++){
  CMD(0x90);DATA(0,0,3,31,0,0,1,223,0);
  CMD(i?0x13:0x10);
  tx(1,i?red:bw,sizeof bw);
  printf("plane %d sent\n",i);
 }
 printf("Image transfer %.3f s\n",now()-start_tx);
 CMD(0);DATA(15);CMD(0x50);DATA(0x13,7);
 CMD(0xe0);DATA(0);CMD(0x41);DATA(0);
 CMD(0x12);
 int ok=wait_ready("refresh",1);
 if(!ok)goto fault;
 CMD(2);
 if(!wait_ready("power off",0))goto fault;
 CMD(7);DATA(0xa5);
 return !ok;
fault:
 fprintf(stderr,"Aborted. No further SPI commands. Check BUSY before retry.\n");
 return 1;
}
int main(int argc,char **argv){
 setbuf(stdout,NULL);
 mock=argc==1||(argc==2&&!strcmp(argv[1],"--dry-run"));
 int watch=argc==2&&!strcmp(argv[1],"--busy");
 int check=argc==2&&!strcmp(argv[1],"--check");
 int frame=argc==2&&!strcmp(argv[1],"--frame");
 if(frame&&(fread(bw,1,sizeof bw,stdin)!=sizeof bw||
            fread(red,1,sizeof red,stdin)!=sizeof red||getchar()!=EOF))return 2;
 if(!frame&&!watch&&!mock&&!check&&!(argc==2&&!strcmp(argv[1],"--test"))){
  fprintf(stderr,"Usage: epd-test [--busy|--check|--dry-run|--test]\n");return 2;
 }
 if(!mock&&!watch&&access("/sys/firmware/devicetree/base/spi@ff1d0000/display@0",F_OK)==0){
  spi=open("/dev/spidev1.0",O_WRONLY);
  if(spi<0)fail("SPI1 missing, check spidev binding");
  uint32_t speed=1000000;
  uint8_t mode=SPI_MODE_0,bits=8;
  if(ioctl(spi,SPI_IOC_WR_MODE,&mode)<0||
     ioctl(spi,SPI_IOC_WR_BITS_PER_WORD,&bits)<0||
     ioctl(spi,SPI_IOC_WR_MAX_SPEED_HZ,&speed)<0)fail("SPI1 setup");
  puts("hardware SPI1, 1 MHz, software CS");
 }
 for(int i=0;!mock&&i<6;i++){
  if(spi>=0&&(i==CLK||i==MOSI))continue;
  if(watch&&i!=BUSY)continue;
  int chip=open(i<4?"/dev/gpiochip1":"/dev/gpiochip3",O_RDONLY);
  if(chip<0)fail("open chip");
  struct gpiochip_info info={0};
  if(ioctl(chip,GPIO_GET_CHIPINFO_IOCTL,&info)<0)fail("chip info");
  if(strcmp(info.label,i<4?"gpio1":"gpio3")){fprintf(stderr,"Unexpected bank %s\n",info.label);return 1;}
  struct gpio_v2_line_info li={.offset=offset[i]};
  if(ioctl(chip,GPIO_V2_GET_LINEINFO_IOCTL,&li)<0)fail("line info");
  printf("pin %d %s:%d %s\n",pins[i],info.label,offset[i],li.consumer);
  if(li.flags&GPIO_V2_LINE_FLAG_USED)return 1;
  if(!check){
   struct gpio_v2_line_request req={.num_lines=1,.offsets={offset[i]}};
   strcpy(req.consumer,"epd-test");
   req.config.flags=i==BUSY?GPIO_V2_LINE_FLAG_INPUT:GPIO_V2_LINE_FLAG_OUTPUT;
   if(i==CS||i==RST){
    req.config.num_attrs=1;
    req.config.attrs[0].mask=1;
    req.config.attrs[0].attr.id=GPIO_V2_LINE_ATTR_ID_OUTPUT_VALUES;
    req.config.attrs[0].attr.values=1;
   }
   if(ioctl(chip,GPIO_V2_GET_LINE_IOCTL,&req)<0)fail("request line");
   fd[i]=req.fd;
  }
  close(chip);
 }
 if(watch)return watch_line();
 if(check)return 0;
 if(mock){
  if(classify(2,0,0,1)!=0||classify(59,0,0,1)!=0||
     classify(60,0,0,1)!=-1||classify(60,1,1,1)!=-1||
     classify(23,0,1,1)!=1)return 2;
  puts("BUSY timeout and recovery simulations passed");
 }
 if(!frame){
 memset(bw,255,sizeof bw);memset(red,255,sizeof red);
 for(int y=0;y<480;y++)for(int x=0;x<100;x++){
  int n=y*100+x;
  if(!x||x==99||y<8||y>=472||x<33)bw[n]=0;
  else if(x>=67)red[n]=0;
 }
 }
 double started=now();
 int rc=refresh();
 printf("Total %.3fs\n",now()-started);
 if(mock)printf("DRY RUN: %d clocks, 2 x 48000 bytes, no GPIO writes\n",cycles);
 return rc;
}
