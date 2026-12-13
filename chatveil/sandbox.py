"""Linux hardening; fail closed on unsupported systems."""

import ctypes as c
import errno


def restrict(*, files=False, local=False):
    import resource

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    libc = c.CDLL(None)
    if libc.prctl(4, 0, 0, 0, 0) or libc.prctl(38, 1, 0, 0, 0):
        raise RuntimeError("process protection unavailable")
    sc = c.CDLL("libseccomp.so.2")
    sc.seccomp_init.restype = c.c_void_p
    ctx = c.c_void_p(sc.seccomp_init(0x7FFF0000))
    if not ctx:
        raise RuntimeError("seccomp unavailable")
    try:
        # Apply the second pass to inference threads created during warm-up.
        if sc.seccomp_attr_set(ctx, 4, 1):
            raise RuntimeError("seccomp thread synchronization unavailable")
        names = "socket connect ptrace process_vm_readv process_vm_writev io_uring_setup"
        if local:
            # Permit AF_UNIX for polkit. Restrict inherited descriptors in the unit too.
            class Compare(c.Structure):
                _fields_ = [
                    ("arg", c.c_uint),
                    ("op", c.c_int),
                    ("a", c.c_uint64),
                    ("b", c.c_uint64),
                ]

            socket_nr = sc.seccomp_syscall_resolve_name(b"socket")
            condition = Compare(0, 1, 1, 0)  # SCMP_CMP_NE, AF_UNIX
            if socket_nr < 0 or sc.seccomp_rule_add_array(
                ctx, 0x50000 | errno.EPERM, socket_nr, 1, c.byref(condition)
            ):
                raise RuntimeError("local sockets unavailable")
            names = names.removeprefix("socket connect ")
        if files:
            names += " open openat openat2 creat execve execveat"
        for name in names.split():
            n = sc.seccomp_syscall_resolve_name(name.encode())
            if n < 0 or sc.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, n, 0):
                raise RuntimeError("seccomp setup failed")
        if sc.seccomp_load(ctx):
            raise RuntimeError("seccomp failed")
    finally:
        sc.seccomp_release(ctx)
