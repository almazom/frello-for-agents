"""Restrict a single Python test process before importing candidate code."""
import os
import resource
import sys
import unittest
import seccomp

resource.setrlimit(resource.RLIMIT_CPU, (4, 5))
resource.setrlimit(resource.RLIMIT_AS, (104857600, 104857600))
resource.setrlimit(resource.RLIMIT_FSIZE, (131072, 131072))
resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
# No socket, process creation, signals to peers, exec, ptrace or new namespaces.
policy = seccomp.SyscallFilter(defaction=seccomp.ERRNO(1))
for name in """read write readv writev close fstat newfstatat statx lseek pread64
getdents64 openat access faccessat readlink readlinkat getcwd chdir mkdir mkdirat
unlink unlinkat rmdir rename renameat fcntl ioctl dup dup2 dup3 brk mmap mprotect
munmap mremap madvise rt_sigaction rt_sigprocmask rt_sigreturn sigaltstack
getpid gettid getuid geteuid getgid getegid getrandom clock_gettime gettimeofday
clock_nanosleep futex uname sched_getaffinity exit exit_group""".split():
    policy.add_rule(seccomp.ALLOW, name)
policy.load()
sys.path.insert(0, os.getcwd())
suite = unittest.defaultTestLoader.discover('.')
result = unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(0 if result.wasSuccessful() and result.testsRun else 1)
