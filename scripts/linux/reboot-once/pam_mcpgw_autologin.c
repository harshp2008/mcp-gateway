/*
 * pam_mcpgw_autologin: give GDM's one-time auto-login the login password, so pam_gnome_keyring unlocks the
 * "login" keyring exactly as on a password login (no "Authentication required" prompts after a remote reboot).
 *
 * How: before rebooting, /usr/local/sbin/mcpgw-reboot-once seals the password to this machine's TPM with
 * `systemd-creds encrypt --with-key=tpm2` into a root-only file. At the auto-login, this module (auth stack of
 * /etc/pam.d/gdm-autologin, placed before pam_gnome_keyring) decrypts it ONCE, deletes the file, and sets
 * PAM_AUTHTOK. pam_gnome_keyring then finds a password and unlocks the keyring.
 *
 * Safety: it acts only when the one-boot flag file exists, the credential is a root-owned 0600 regular file
 * younger than max_age seconds, and the user is the one in the autologin-user file. It always returns
 * PAM_IGNORE, so it can never make a login fail. The password is never written anywhere and is wiped after use.
 *
 * Options (for tests; only root writes /etc/pam.d): flag=PATH cred=PATH user_file=PATH max_age=SECONDS
 * name=CREDNAME owner_uid=N (who must own the credential, default 0) decrypt_cmd=PATH (run as PATH CRED instead of
 * systemd-creds; prints the password).
 * Undo: remove its line from /etc/pam.d/gdm-autologin (scripts/linux/reboot-once/install.sh --uninstall-pam).
 */
#define _GNU_SOURCE
#define PAM_SM_AUTH
#include <security/pam_modules.h>
#include <security/pam_ext.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <syslog.h>
#include <time.h>
#include <unistd.h>

#define MAXPW 4096

static const char *opt(int argc, const char **argv, const char *key, const char *def) {
    size_t n = strlen(key);
    for (int i = 0; i < argc; i++)
        if (strncmp(argv[i], key, n) == 0 && argv[i][n] == '=') return argv[i] + n + 1;
    return def;
}

static int same_user(const char *path, const char *user) {
    char line[256] = {0};
    FILE *f = fopen(path, "re");
    if (!f) return 0;
    if (!fgets(line, sizeof line, f)) { fclose(f); return 0; }
    fclose(f);
    line[strcspn(line, "\r\n")] = 0;
    return line[0] && strcmp(line, user) == 0;
}

PAM_EXTERN int pam_sm_authenticate(pam_handle_t *pamh, int flags, int argc, const char **argv) {
    (void)flags;
    const char *flag = opt(argc, argv, "flag", "/var/lib/mcpgw/autologin-once");
    const char *cred = opt(argc, argv, "cred", "/var/lib/mcpgw/autologin-once.cred");
    const char *ufile = opt(argc, argv, "user_file", "/etc/mcpgw/autologin-user");
    const char *name = opt(argc, argv, "name", "mcpgw-autologin");
    long max_age = atol(opt(argc, argv, "max_age", "1800"));
    uid_t owner = (uid_t)atol(opt(argc, argv, "owner_uid", "0"));
    const char *dcmd = opt(argc, argv, "decrypt_cmd", NULL);
    struct stat st;
    const char *user = NULL;

    if (stat(flag, &st) != 0) return PAM_IGNORE;                 /* not a one-time auto-login boot */
    if (lstat(cred, &st) != 0) return PAM_IGNORE;                 /* nothing sealed */
    if (!S_ISREG(st.st_mode) || st.st_uid != owner || (st.st_mode & 077)) {
        pam_syslog(pamh, LOG_WARNING, "credential not a root-only file; ignored");
        unlink(cred);
        return PAM_IGNORE;
    }
    if (max_age > 0 && time(NULL) - st.st_mtime > max_age) {
        pam_syslog(pamh, LOG_NOTICE, "credential too old; deleted");
        unlink(cred);
        return PAM_IGNORE;
    }
    if (pam_get_user(pamh, &user, NULL) != PAM_SUCCESS || !user || !same_user(ufile, user)) {
        pam_syslog(pamh, LOG_NOTICE, "user is not the auto-login user; ignored");
        return PAM_IGNORE;
    }

    int p[2];
    if (pipe2(p, O_CLOEXEC) != 0) return PAM_IGNORE;
    pid_t pid = fork();
    if (pid < 0) { close(p[0]); close(p[1]); return PAM_IGNORE; }
    if (pid == 0) {
        int devnull = open("/dev/null", O_RDWR);
        if (devnull >= 0) { dup2(devnull, 0); dup2(devnull, 2); }
        dup2(p[1], 1);
        char namearg[300];
        snprintf(namearg, sizeof namearg, "--name=%s", name);
        if (dcmd) execl(dcmd, dcmd, cred, (char *)NULL);
        else execl("/usr/bin/systemd-creds", "systemd-creds", "decrypt", namearg, cred, "-", (char *)NULL);
        _exit(127);
    }
    close(p[1]);
    char *buf = calloc(1, MAXPW + 1);
    size_t len = 0;
    if (buf) {
        ssize_t r;
        while (len < MAXPW && (r = read(p[0], buf + len, MAXPW - len)) != 0) {
            if (r < 0) { if (errno == EINTR) continue; break; }
            len += (size_t)r;
        }
    }
    close(p[0]);
    int status = 0;
    while (waitpid(pid, &status, 0) < 0 && errno == EINTR) {}
    unlink(cred);                                                  /* one use only, whatever happened */

    if (buf && WIFEXITED(status) && WEXITSTATUS(status) == 0 && len > 0 && len < MAXPW) {
        while (len > 0 && (buf[len - 1] == '\n' || buf[len - 1] == '\r')) buf[--len] = 0;
        if (len > 0 && memchr(buf, 0, len) == NULL) {
            if (pam_set_item(pamh, PAM_AUTHTOK, buf) == PAM_SUCCESS)
                pam_syslog(pamh, LOG_INFO, "login password supplied for the one-time auto-login");
        }
    } else {
        pam_syslog(pamh, LOG_WARNING, "could not decrypt the credential; keyring stays locked");
    }
    if (buf) { explicit_bzero(buf, MAXPW + 1); free(buf); }
    return PAM_IGNORE;
}

PAM_EXTERN int pam_sm_setcred(pam_handle_t *pamh, int flags, int argc, const char **argv) {
    (void)pamh; (void)flags; (void)argc; (void)argv;
    return PAM_IGNORE;
}
