/* Launch the bundled GUI interpreter with paths relative to this executable. */
#include <windows.h>
#include <wchar.h>

static int fail(void)
{
    MessageBoxW(NULL, L"APEX-GUI could not start. Extract the entire ZIP to one folder, then open APEX-GUI.exe.",
                L"APEX-GUI", MB_OK | MB_ICONERROR);
    return 1;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, LPWSTR arguments, int show)
{
    static WCHAR folder[32768];
    static WCHAR interpreter[32768];
    static WCHAR command[32768];
    DWORD length = GetModuleFileNameW(NULL, folder, ARRAYSIZE(folder));
    if (!length || length == ARRAYSIZE(folder))
        return fail();

    WCHAR *separator = wcsrchr(folder, L'\\');
    if (!separator)
        return fail();
    separator[1] = L'\0';

    int n = swprintf(interpreter, ARRAYSIZE(interpreter), L"%lsruntime\\pythonw.exe", folder);
    if (n < 0 || n >= (int)ARRAYSIZE(interpreter))
        return fail();
    n = swprintf(command, ARRAYSIZE(command), L"\"%ls\" \"%lsapp\\launch.py\" %ls", interpreter, folder, arguments);
    if (n < 0 || n >= (int)ARRAYSIZE(command))
        return fail();

    STARTUPINFOW startup = {0};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION process = {0};
    if (!CreateProcessW(interpreter, command, NULL, NULL, FALSE, 0, NULL, folder, &startup, &process))
        return fail();
    CloseHandle(process.hThread);
    DWORD exit_code = 1;
    if (WaitForSingleObject(process.hProcess, INFINITE) == WAIT_OBJECT_0)
        GetExitCodeProcess(process.hProcess, &exit_code);
    CloseHandle(process.hProcess);
    return (int)exit_code;
}
