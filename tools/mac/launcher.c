/* Lumen.app/Contents/MacOS/Lumen (tools/make_mac.py compiles it).

   A Mac wants the program of an app to be one real program inside it: the Dock's name and icon, the menu bar and what the
   user allows (screen, microphone) all go by that. So Lumen's Python runs inside this one:

     Lumen                      the app, as Finder starts it (also with --config FILE, --task ID)
     Lumen -m codedoctor ...    that Python, as python3 would run it: what Lumen starts itself (sys.executable)

   Contents/Helpers/Lumen Tool.app is the same program once more (LUMEN_TOOL), for the tools beside the chat: an app of its
   own kind, without a place in the Dock, so that a tool's window never looks like a second Lumen.

   Nothing is ever written into the app: it is signed as a whole, and one file more would break the signature. */
#include <Python.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdlib.h>
#include <string.h>

#ifdef LUMEN_TOOL
#define UP 5 /* Lumen.app/Contents/Helpers/Lumen Tool.app/Contents/MacOS/Lumen Tool */
#else
#define UP 2 /* Lumen.app/Contents/MacOS/Lumen */
#endif

static int fail(PyConfig *config, PyStatus status) {
    PyConfig_Clear(config);
    Py_ExitStatusException(status);
    return 1;
}

int main(int argc, char **argv) {
    char found[PATH_MAX], exe[PATH_MAX], home[PATH_MAX + 32];
    uint32_t size = sizeof found;
    if (_NSGetExecutablePath(found, &size) != 0 || realpath(found, exe) == NULL) return 1;
    strcpy(home, exe);
    for (int up = 0; up < UP; up++) *strrchr(home, '/') = 0; /* .../Lumen.app/Contents */
    strcat(home, "/Resources/python");

    int app = UP == 2 && (argc == 1 || strncmp(argv[1], "-psn_", 5) == 0 || strcmp(argv[1], "--config") == 0 || strcmp(argv[1], "--task") == 0);
    char *own[argc + 3];
    int n = 0;
    own[n++] = exe;
    if (app) {
        own[n++] = "-m";
        own[n++] = "codedoctor.desktop.app";
    }
    for (int i = 1; i < argc; i++)
        if (!app || strncmp(argv[i], "-psn_", 5) != 0) own[n++] = argv[i];
    own[n] = NULL;

    PyPreConfig pre;
    PyPreConfig_InitPythonConfig(&pre);
    pre.utf8_mode = 1; /* Finder gives a program no language: without this, files would be read as ASCII */
    if (app) pre.use_environment = 0;
    PyStatus status = Py_PreInitializeFromBytesArgs(&pre, n, own);
    if (PyStatus_Exception(status)) Py_ExitStatusException(status);

    PyConfig config;
    PyConfig_InitPythonConfig(&config);
    if (app) {
        config.use_environment = 0;
        config.safe_path = 1;
    }
    config.user_site_directory = 0; /* another PySide6 of the user's own must not come first */
    config.write_bytecode = 0;
    status = PyConfig_SetBytesString(&config, &config.home, home);
    if (PyStatus_Exception(status)) return fail(&config, status);
    status = PyConfig_SetBytesString(&config, &config.executable, exe);
    if (PyStatus_Exception(status)) return fail(&config, status);
    status = PyConfig_SetBytesArgv(&config, n, own);
    if (PyStatus_Exception(status)) return fail(&config, status);
    status = Py_InitializeFromConfig(&config);
    if (PyStatus_Exception(status)) return fail(&config, status);
    PyConfig_Clear(&config);
    return Py_RunMain();
}
