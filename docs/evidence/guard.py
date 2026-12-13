import ctypes as c,socket,errno,resource
def guard():
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    assert c.CDLL(None).prctl(4,0,0,0,0)==0
    s=c.CDLL('libseccomp.so.2')
    s.seccomp_init.restype=c.c_void_p
    ctx=c.c_void_p(s.seccomp_init(0x7fff0000))
    for name in [b'socket',b'connect']:
        n=s.seccomp_syscall_resolve_name(name)
        assert n>=0 and s.seccomp_rule_add(ctx,0x50000|errno.EPERM,n,0)==0
    assert s.seccomp_load(ctx)==0
    for af in (socket.AF_INET,socket.AF_INET6):
        try: socket.socket(af)
        except PermissionError: continue
        raise AssertionError()
if __name__=='__main__':
    socket.socket().close()
    guard()
    print('socket before OK, after denied IPv4/6; dumpable=0, core limit=0')
