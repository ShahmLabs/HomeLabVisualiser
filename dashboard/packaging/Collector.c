// Keep Python's executable identity for the collector's isolated probe subprocesses.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shlobj.h>
#include <Python.h>

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR args, int show)
{
    if ((*args && wcscmp(args, L"--background")) || IsUserAnAdmin())
        return 2;
    wchar_t entry[MAX_PATH];
    DWORD length = GetModuleFileNameW(NULL, entry, MAX_PATH);
    if (!length || length >= MAX_PATH)
        return 3;
    wchar_t *name = wcsrchr(entry, L'\\');
    if (!name || wcscpy_s(name + 1, MAX_PATH - (name + 1 - entry), L"server.py"))
        return 3;
    if (!LoadLibraryExW(L"C:\\Program Files\\Python313\\python313.dll", NULL,
                        LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32))
        return 4;

    wchar_t *argv[] = {entry, args};
    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    config.write_bytecode = 0;
    PyStatus status = PyConfig_SetArgv(&config, *args ? 2 : 1, argv);
    if (!PyStatus_Exception(status))
        status = PyConfig_SetString(&config, &config.executable, L"C:\\Program Files\\Python313\\pythonw.exe");
    if (!PyStatus_Exception(status))
        status = PyConfig_SetString(&config, &config.run_command,
            L"import os, sys\nsys.path.insert(0, os.path.dirname(sys.argv[0]))\nimport server\nserver.launch()\n");
    if (!PyStatus_Exception(status)) status = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    if (PyStatus_Exception(status)) return 5;
    return Py_RunMain();
}
