// MINIAI desktop integration for the RustDesk 1.5.5 Linux GUI runner.
// Local consent for the two user-profile settings panels only. No command
// execution or privilege changes. Other actions stay with RustDesk itself.
#pragma once
#include <cstring>
#include <unistd.h>
#include <sys/socket.h>
#include <sys/prctl.h>
#include <sys/un.h>
#include <poll.h>

static bool profile_settings_request(int argc, char** argv) {
  return argc == 4 && !strcmp(argv[1], "-gtk-sudo") &&
         !strcmp(argv[2], "gui") && !strcmp(argv[3], "echo");
}

static int local_settings_consent() {
  if (getuid() != 1000 || geteuid() != getuid() ||
      prctl(PR_GET_NO_NEW_PRIVS, 0, 0, 0, 0) != 1) return 1;
  sockaddr_un addr = {};
  addr.sun_family = AF_UNIX;
  strcpy(addr.sun_path, "/run/user/1000/miniai-profile-consent.sock");
  int fd = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
  if (fd < 0) return 1;
  bool ok = connect(fd, (const sockaddr*)&addr, sizeof(addr)) == 0;
  struct ucred cred = {};
  socklen_t len = sizeof(cred);
  ok = ok && getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &cred, &len) == 0 &&
       cred.uid == getuid() && cred.pid == 0; // desktop peer outside this PID namespace
  pollfd wait = {fd, POLLIN, 0};
  char answer[2] = {};
  ok = ok && send(fd, "P", 1, MSG_NOSIGNAL) == 1 &&
       poll(&wait, 1, 50000) == 1 && (wait.revents & POLLIN) &&
       recv(fd, answer, sizeof(answer), 0) == 1 && answer[0] == 'Y';
  close(fd);
  return ok ? 0 : 1;
}
