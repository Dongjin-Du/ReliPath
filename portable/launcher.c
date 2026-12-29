// Windows x64 controller. Only the server and its workers belong to the job.
#define UNICODE
#define _UNICODE
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <stdio.h>
#include <wchar.h>
#include <stdlib.h>
#include <stdint.h>

static const wchar_t title[] = L"relipath";
static const wchar_t class_name[] = L"relipath.Portable.Main";
enum { OPEN_BROWSER = 101, STOP_APP, REOPEN = WM_APP + 1 };

static HANDLE job, server, stop_event, read_pipe;
static HWND view, address, status;
static HFONT font, heading;
static BOOL testing, closing;
static DWORD stop_time, start_time;
static int dpi = 96, result;
static wchar_t url[80], directory[32768], executable[32768], cmd[32768];
static char reply[4096];
static DWORD received;

static const wchar_t *ui(const wchar_t *en, const wchar_t *zh) {
    return PRIMARYLANGID(GetUserDefaultUILanguage()) == LANG_CHINESE ? zh : en;
}

static int px(int size) { return MulDiv(size, dpi, 96); }

static void report(HWND parent, const wchar_t *message) {
    if (testing) {
        char utf8[8192];
        int n = WideCharToMultiByte(CP_UTF8, 0, message, -1, utf8, sizeof utf8, NULL, NULL);
        DWORD count;
        if (n > 1) WriteFile(GetStdHandle(STD_ERROR_HANDLE), utf8, n-1, &count, NULL);
    } else {
        MessageBoxW(parent, message, title, MB_ICONERROR | MB_OK);
    }
}

static HWND widget(HWND w, LPCWSTR cls, LPCWSTR caption, DWORD flags,
                   int x, int y, int width, int height, int id, HFONT f) {
    HWND item = CreateWindowExW(0, cls, caption, WS_CHILD | WS_VISIBLE | flags,
        px(x), px(y), px(width), px(height), w, (HMENU)(INT_PTR)id, NULL, NULL);
    SendMessageW(item, WM_SETFONT, (WPARAM)f, TRUE);
    return item;
}

static BOOL start_service(void) {
    DWORD n = GetModuleFileNameW(NULL, directory, ARRAYSIZE(directory));
    if (n == 0 || n >= ARRAYSIZE(directory)) return FALSE;
    wchar_t *sep = wcsrchr(directory, L'\\');
    if (!sep || n > 32500) return FALSE;
    *sep = 0;
    swprintf(executable, ARRAYSIZE(executable), L"%ls\\runtime\\pythonw.exe", directory);
    if (GetFileAttributesW(executable) == INVALID_FILE_ATTRIBUTES) return FALSE;

    job = CreateJobObjectW(NULL, NULL);
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limits = {0};
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
    if (!job || !SetInformationJobObject(job, JobObjectExtendedLimitInformation,
                                        &limits, sizeof limits)) return FALSE;
    SECURITY_ATTRIBUTES inherit = {sizeof(SECURITY_ATTRIBUTES), NULL, TRUE};
    stop_event = CreateEventW(&inherit, TRUE, FALSE, NULL);
    HANDLE writer;
    if (!stop_event || !CreatePipe(&read_pipe, &writer, &inherit, 8192)) return FALSE;
    if (!SetHandleInformation(read_pipe, HANDLE_FLAG_INHERIT, 0)) {
        CloseHandle(writer);
        return FALSE;
    }
    swprintf(cmd, ARRAYSIZE(cmd), L"\"%ls\" -I -B -m desktop %llu %llu", executable,
        (unsigned long long)(uintptr_t)writer, (unsigned long long)(uintptr_t)stop_event);
    // The pool allocates one process per worker. Keep BLAS threads within that budget.
    SetEnvironmentVariableW(L"OPENBLAS_NUM_THREADS", L"1");
    SetEnvironmentVariableW(L"OMP_NUM_THREADS", L"1");
    SetEnvironmentVariableW(L"MKL_NUM_THREADS", L"1");
    STARTUPINFOW si = {0};
    PROCESS_INFORMATION pi = {0};
    si.cb = sizeof si;
    BOOL ok = CreateProcessW(executable, cmd, NULL, NULL, TRUE, CREATE_SUSPENDED | CREATE_NO_WINDOW,
                             NULL, directory, &si, &pi);
    CloseHandle(writer);
    if (!ok) return FALSE;
    server = pi.hProcess;
    if (!AssignProcessToJobObject(job, server) || ResumeThread(pi.hThread) == (DWORD)-1) {
        TerminateProcess(server, 1);
        CloseHandle(pi.hThread);
        return FALSE;
    }
    CloseHandle(pi.hThread);
    start_time = GetTickCount();
    return TRUE;
}

static void open_browser(HWND w) {
    if (!url[0] || testing || closing) return;
    if ((INT_PTR)ShellExecuteW(w, L"open", url, NULL, NULL, SW_SHOWNORMAL) <= 32)
        SetWindowTextW(status,ui(L"Copy the address above into your browser.", L"请复制上方地址，粘贴到浏览器地址栏。"));
}

static void fail(HWND w, LPCWSTR reason) {
    KillTimer(w, 1);
    result = 1;
    report(w, reason);
    DestroyWindow(w);
}

static void poll(HWND w) {
    DWORD available = 0, got = 0, code = 0;
    if (!url[0] && !closing && received < sizeof reply - 1 &&
        PeekNamedPipe(read_pipe, NULL, 0, NULL, &available, NULL) && available &&
        ReadFile(read_pipe, reply + received, sizeof(reply)-1-received, &got, NULL)) {
        received += got;
        reply[received] = 0;
        if (strncmp(reply, "ERROR ", 6) == 0) {
            wchar_t message[4096];
            MultiByteToWideChar(CP_UTF8, 0, reply, -1, message, ARRAYSIZE(message));
            fail(w, message);
            return;
        }
        if (strchr(reply, '\n')) {
            char *end = NULL;
            long port = strtol(reply, &end, 10);
            if (port < 1 || port > 65535 || *end != '\n') {
                fail(w, ui(L"Invalid local address.", L"本地服务地址无效。"));
                return;
            }
            swprintf(url, ARRAYSIZE(url), L"http://127.0.0.1:%ld/", port);
            SetWindowTextW(address, url);
            SetWindowTextW(status, ui(L"Running locally. You can reopen the browser here.", L"本机服务运行中。关闭网页后，可在这里重新打开。"));
            EnableWindow(view, TRUE);
            if (testing) {
                char line[80];
                int len = snprintf(line, sizeof line, "http://127.0.0.1:%ld/\n", port);
                WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), line, len, &got, NULL);
            } else open_browser(w);
        }
    }
    if (WaitForSingleObject(server, 0) == WAIT_OBJECT_0) {
        GetExitCodeProcess(server, &code);
        if (!closing && (code || !url[0])) {
            fail(w, ui(L"The local server stopped. Extract the entire ZIP to a local folder and try again.", L"本地服务意外结束。请完整解压到本机文件夹，再重新启动。"));
        } else DestroyWindow(w);
    } else if (closing && GetTickCount() - stop_time > 10000) {
        DestroyWindow(w);
    } else if (!closing && !url[0] && GetTickCount() - start_time > 120000) {
        fail(w, ui(L"Startup took over two minutes. Check that all files have been extracted.", L"本地服务未能在两分钟内启动。请检查文件是否解压完整。"));
    }
}

static LRESULT CALLBACK window_proc(HWND w, UINT msg, WPARAM wp, LPARAM lp) {
    switch (msg) {
    case WM_CREATE:
        font = CreateFontW(-px(15),0,0,0,FW_NORMAL,0,0,0,DEFAULT_CHARSET,0,0,CLEARTYPE_QUALITY,0,ui(L"Segoe UI", L"Microsoft YaHei UI"));
        heading = CreateFontW(-px(21),0,0,0,FW_SEMIBOLD,0,0,0,DEFAULT_CHARSET,0,0,CLEARTYPE_QUALITY,0,ui(L"Segoe UI", L"Microsoft YaHei UI"));
        widget(w,L"STATIC",ui(L"relipath  ·  Reliability workbench", L"relipath  ·  可靠性工作台"),0,22,18,390,34,0,heading);
        address = widget(w,L"EDIT",ui(L"Loading local runtime…", L"正在加载本地计算环境…"),ES_READONLY|WS_TABSTOP,22,62,405,26,0,font);
        status = widget(w,L"STATIC",ui(L"Your browser will open when the workbench is ready.", L"工作台就绪后会自动打开浏览器。"),0,22,95,405,30,0,font);
        view = widget(w,L"BUTTON",ui(L"Open browser", L"打开浏览器"),WS_DISABLED|WS_TABSTOP|BS_DEFPUSHBUTTON,20,140,185,39,OPEN_BROWSER,font);
        widget(w,L"BUTTON",ui(L"Exit", L"退出程序"),WS_TABSTOP,220,140,185,39,STOP_APP,font);
        return 0;
    case WM_TIMER:
        poll(w);
        return 0;
    case REOPEN:
        ShowWindow(w, SW_RESTORE);
        SetForegroundWindow(w);
        open_browser(w);
        return 0;
    case WM_COMMAND:
        if (LOWORD(wp)==OPEN_BROWSER) open_browser(w);
        if (LOWORD(wp)==STOP_APP) SendMessageW(w, WM_CLOSE, 0, 0);
        return 0;
    case WM_CLOSE:
        if (closing) return 0;
        if (!testing && url[0] && MessageBoxW(w,
            ui(L"Exiting stops the simulation and clears data in memory. Save your project and CSV first.\n\nExit now?", L"退出将停止计算并清除内存数据。请先保存项目和 CSV。\n\n确定退出？"),
            title, MB_YESNO|MB_DEFBUTTON2|MB_ICONQUESTION) != IDYES) return 0;
        closing = TRUE;
        stop_time = GetTickCount();
        SetEvent(stop_event);
        EnableWindow(view,FALSE);
        SetWindowTextW(status,ui(L"Shutting down the server and workers…", L"正在停止本地服务与计算进程…"));
        return 0;
    case WM_DESTROY:
        KillTimer(w, 1);
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(w, msg, wp, lp);
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE prev, LPWSTR args, int show) {
    testing = wcscmp(args, L"--no-browser") == 0;
    HANDLE mutex = CreateMutexW(NULL, FALSE, L"Local\\relipath.Workbench.Desktop");
    if (!mutex) return 1;
    if (GetLastError()==ERROR_ALREADY_EXISTS) {
        HWND current = FindWindowW(class_name,NULL);
        if (current) PostMessageW(current, REOPEN, 0, 0);
        CloseHandle(mutex);
        return 0;
    }
    SetProcessDPIAware();
    HDC screen = GetDC(NULL);
    dpi = GetDeviceCaps(screen,LOGPIXELSY);
    ReleaseDC(NULL,screen);
    WNDCLASSW c = {0};
    c.lpfnWndProc=window_proc;
    c.hInstance=instance;
    c.hIcon=LoadIconW(instance,MAKEINTRESOURCEW(1));
    c.hCursor=LoadCursorW(NULL,IDC_ARROW);
    c.hbrBackground=(HBRUSH)(COLOR_BTNFACE+1);
    c.lpszClassName=class_name;
    if (!RegisterClassW(&c)) return 1;
    DWORD style=WS_OVERLAPPED|WS_CAPTION|WS_SYSMENU|WS_MINIMIZEBOX;
    RECT rect={0,0,px(427),px(200)};
    AdjustWindowRect(&rect,style,FALSE);
    HWND w=CreateWindowW(class_name,title,style,CW_USEDEFAULT,CW_USEDEFAULT,
        rect.right-rect.left,rect.bottom-rect.top,NULL,NULL,instance,NULL);
    if (!w) return 1;
    ShowWindow(w, SW_SHOWNORMAL);
    UpdateWindow(w);
    if (!start_service()) {
        fail(w,ui(L"Cannot start the runtime. Extract the entire ZIP, keep the runtime folder and double-click relipath.exe.", L"无法启动计算环境。请将 ZIP 全部解压，保留 runtime 文件夹，再双击 relipath.exe。"));
    } else SetTimer(w,1,150,NULL);
    MSG msg;
    while (GetMessageW(&msg,NULL,0,0)>0) {
        if (!IsDialogMessageW(w,&msg)) {
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
    }
    if (job) CloseHandle(job);
    if (server) CloseHandle(server);
    if (stop_event) CloseHandle(stop_event);
    if (read_pipe) CloseHandle(read_pipe);
    DeleteObject(font);
    DeleteObject(heading);
    CloseHandle(mutex);
    return result;
}
