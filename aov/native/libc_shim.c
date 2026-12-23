// Hot libc functions for vm.py, compiled for arm64 with the Android NDK. Everything else of libc is Python in vm.py.
typedef unsigned long u64; typedef unsigned char u8; typedef unsigned int u32;
void *s_memcpy(void*d,const void*s,u64 n){u8*a=d;const u8*b=s;while(n>=16){__builtin_memcpy(a,b,16);a+=16;b+=16;n-=16;}while(n--)*a++=*b++;return d;}
void *s_memmove(void*d,const void*s,u64 n){u8*a=d;const u8*b=s;if(a<=b||a>=b+n)return s_memcpy(d,s,n);while(n--)a[n]=b[n];return d;}
void *s_memset(void*d,int c,u64 n){u8*a=d;u64 v=0x0101010101010101ul*(u8)c;while(n>=16){__builtin_memcpy(a,&v,8);__builtin_memcpy(a+8,&v,8);a+=16;n-=16;}while(n--)*a++=c;return d;}
int s_memcmp(const void*x,const void*y,u64 n){const u8*a=x,*b=y;for(;n--;a++,b++)if(*a!=*b)return *a-*b;return 0;}
void *s_memchr(const void*x,int c,u64 n){const u8*a=x;for(;n--;a++)if(*a==(u8)c)return(void*)a;return 0;}
u64 s_strlen(const char*s){const char*p=s;while(*p)p++;return p-s;}
int s_strcmp(const char*a,const char*b){while(*a&&*a==*b)a++,b++;return(u8)*a-(u8)*b;}
int s_strncmp(const char*a,const char*b,u64 n){for(;n&&*a&&*a==*b;n--)a++,b++;return n?(u8)*a-(u8)*b:0;}
char*s_strcpy(char*d,const char*s){char*r=d;while((*d++=*s++));return r;}
char*s_strncpy(char*d,const char*s,u64 n){char*r=d;while(n&&*s)*d++=*s++,n--;while(n--)*d++=0;return r;}
char*s_strchr(const char*s,int c){for(;;s++){if(*s==(char)c)return(char*)s;if(!*s)return 0;}}
char*s_strrchr(const char*s,int c){char*r=0;for(;;s++){if(*s==(char)c)r=(char*)s;if(!*s)return r;}}
void*s_bsearch(const void*k,const void*b,u64 n,u64 w,int(*c)(const void*,const void*)){u64 l=0;while(l<n){u64 m=(l+n)/2;const u8*p=(const u8*)b+m*w;int r=c(k,p);if(!r)return(void*)p;if(r<0)n=m;else l=m+1;}return 0;}
static void sw(u8*a,u8*b,u64 w){while(w--){u8 t=*a;*a++=*b;*b++=t;}}
void s_qsort(void*v,u64 n,u64 w,int(*c)(const void*,const void*)){u8*b=v;if(n<2)return;for(u64 s=n/2;s--;)for(u64 r=s;;){u64 k=2*r+1;if(k>=n)break;if(k+1<n&&c(b+k*w,b+(k+1)*w)<0)k++;if(c(b+r*w,b+k*w)>=0)break;sw(b+r*w,b+k*w,w);r=k;}
 for(u64 e=n-1;e;e--){sw(b,b+e*w,w);for(u64 r=0;;){u64 k=2*r+1;if(k>=e)break;if(k+1<e&&c(b+k*w,b+(k+1)*w)<0)k++;if(c(b+r*w,b+k*w)>=0)break;sw(b+r*w,b+k*w,w);r=k;}}}
int s_zero(void){return 0;}
u64 s_pthread_self(void){u64 t;__asm__("mrs %0, tpidr_el0":"=r"(t));return t;}
u64 s_towlower(u64 c){return c>='A'&&c<='Z'?c+32:c;} u64 s_towupper(u64 c){return c>='a'&&c<='z'?c-32:c;}
