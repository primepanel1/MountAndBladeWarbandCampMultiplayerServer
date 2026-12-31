/* wor_sleep <port> <idle seconds>: a server nobody plays on stands still.
 *
 * No packet for <idle seconds>: the game is stopped (SIGSTOP), so it costs no
 * CPU but keeps its map in memory. The first packet that waits at its port
 * wakes it, long before the player's game gives up asking. */
#include <dirent.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

static long packets(void) {              /* that arrived here, read or not */
    char line[512]; long n = -1; FILE *f = fopen("/proc/net/snmp", "r");
    if (!f) return -1;
    while (fgets(line, sizeof line, f)) if (sscanf(line, "Ip: %*d %*d %ld", &n) == 1) break;
    fclose(f); return n;
}
static int waiting(unsigned port) {      /* bytes at the game's port; -1: it is not open */
    char line[512]; unsigned p, tx, rx; int most = -1; FILE *f = fopen("/proc/net/udp", "r");
    if (!f) return -1;
    while (fgets(line, sizeof line, f))
        if (sscanf(line, " %*d: %*8x:%x %*8x:%*x %*x %x:%x", &p, &tx, &rx) == 3 && p == port && (int)rx > most) most = (int)rx;
    fclose(f); return most;
}
static void game(int sig) {               /* and its console window, which never rests */
    char path[300], name[64]; struct dirent *e; DIR *d = opendir("/proc");
    if (!d) return;
    while ((e = readdir(d))) {
        if (e->d_name[0] < '1' || e->d_name[0] > '9') continue;
        snprintf(path, sizeof path, "/proc/%s/cmdline"   /* Wine names it "Main Thread" */, e->d_name);
        FILE *f = fopen(path, "r");
        if (!f) continue;
        if (fgets(name, sizeof name, f) && (!strncmp(name, "mb_warband", 10) || strstr(name, "conhost.exe"))) kill(atoi(e->d_name), sig);
        fclose(f);
    }
    closedir(d);
}
static void say(const char *what) {
    char at[16]; time_t t = time(0); strftime(at, sizeof at, "%H:%M:%S", localtime(&t));
    printf("%s - %s\n", at, what); fflush(stdout);
}
int main(int argc, char **argv) {
    if (argc < 3) return 2;
    unsigned port = atoi(argv[1]); double idle = atof(argv[2]), quiet = 0;
    long seen = packets();
    while (waiting(port) < 0) sleep(1);
    sleep(10);                                  /* the first seconds of the map */
    for (;;) {
        sleep(1);
        long n = packets();
        if (n != seen || waiting(port) > 0) { seen = n; quiet = 0; continue; }
        if ((quiet += 1) < idle) continue;
        game(SIGSTOP); say("nobody here, asleep");
        for (seen = packets(); ; usleep(100000)) {      /* counting is cheap, looking at the port is not */
            if ((n = packets()) == seen) continue;
            seen = n;
            if (waiting(port) != 0) break;
        }
        game(SIGCONT); say("somebody comes, awake");
        seen = packets(); quiet = 0;
    }
}
