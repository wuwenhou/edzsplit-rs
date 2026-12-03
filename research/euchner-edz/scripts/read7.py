import ctypes as c, ctypes.util
L=c.CDLL(ctypes.util.find_library('archive'))
def f(n,t,a):
 x=getattr(L,n); x.restype=t;x.argtypes=a;return x
P=c.c_void_p; I=c.c_int; S=c.c_char_p; Z=c.c_size_t
new=f('archive_read_new',P,[]); support=f('archive_read_support_format_7zip',I,[P]); op=f('archive_read_open_filename',I,[P,S,Z]); nxt=f('archive_read_next_header',I,[P,c.POINTER(P)]); name=f('archive_entry_pathname',S,[P]); data=f('archive_read_data',c.c_ssize_t,[P,P,Z]); free=f('archive_read_free',I,[P]); err=f('archive_error_string',S,[P])
def read7(path):
 a=new();support(a); assert op(a,str(path).encode(),10240)==0,err(a); out={}; e=P(); buf=c.create_string_buffer(65536)
 try:
  while True:
   v=nxt(a,c.byref(e))
   if v==1:break
   assert v==0,err(a)
   n=name(e).decode(); b=bytearray()
   while True:
    k=data(a,buf,len(buf)); assert k>=0,err(a)
    if not k:break
    b.extend(buf.raw[:k])
   out[n]=bytes(b)
  return out
 finally:free(a)
