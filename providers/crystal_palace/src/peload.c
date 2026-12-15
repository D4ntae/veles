/*
 * PE loading niceties ported from the main loader's PE processor
 * (plugins/processor/pe). These functions give the Crystal Palace loader
 * the same "map it properly" behavior: allocate read/write (not RWX),
 * honor the preferred image base when possible, apply per-section memory
 * protections, run TLS callbacks, and erase the mapped PE headers.
 */

#include <windows.h>
#include "peload.h"

/*
 * Our Win32 API access is via Crystal Palace DFR. These calls are rewritten
 * into hash lookups at link time (see loader.spec: dfr "resolve" "ror13").
 */
WINBASEAPI LPVOID WINAPI KERNEL32$VirtualAlloc(LPVOID lpAddress, SIZE_T dwSize, DWORD flAllocationType, DWORD flProtect);
WINBASEAPI BOOL WINAPI KERNEL32$VirtualProtect(LPVOID lpAddress, SIZE_T dwSize, DWORD flNewProtect, PDWORD lpflOldProtect);

/*
 * Port of validate_pe_headers(): sanity check that the appended blob is a PE
 * image this loader knows how to map. Returns TRUE when it is.
 */
BOOL ValidateImage(char *src) {
    PIMAGE_DOS_HEADER dos;
    PIMAGE_NT_HEADERS nt;

    if (src == NULL) return FALSE;

    dos = (PIMAGE_DOS_HEADER)src;
    if (dos->e_magic != IMAGE_DOS_SIGNATURE) return FALSE;

    nt = (PIMAGE_NT_HEADERS)(src + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE) return FALSE;

#ifdef WIN_X64
    if (nt->FileHeader.Machine != IMAGE_FILE_MACHINE_AMD64) return FALSE;
#endif
#ifdef WIN_X86
    if (nt->FileHeader.Machine != IMAGE_FILE_MACHINE_I386) return FALSE;
#endif

    return TRUE;
}

/*
 * Port of allocate_image_memory(): reserve/commit the image as PAGE_READWRITE
 * (not RWX like the original loader) and try the image's preferred base first.
 * A hit at the preferred base means the delta is zero and ProcessRelocations
 * inside LoadDLL has nothing to do. Falls back to any base the OS picks.
 */
char *AllocateImage(DLLDATA *data) {
    SIZE_T size = data->OptionalHeader->SizeOfImage;
    char *dst;

    dst = KERNEL32$VirtualAlloc((LPVOID)data->OptionalHeader->ImageBase, size, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE);
    if (dst != NULL) return dst;

    return KERNEL32$VirtualAlloc(NULL, size, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE);
}

/*
 * Port of set_section_permissions(): walk the section table and give each
 * section the least permissive protection its characteristics allow, instead
 * of leaving the whole image RWX. Note the if/else chain: PIC forbids switch
 * statements (they generate jump tables Crystal Palace can't transform).
 */
void SetSectionPermissions(DLLDATA *data, char *dst) {
    PIMAGE_SECTION_HEADER section = IMAGE_FIRST_SECTION(data->NtHeaders);
    WORD numSections = data->NtHeaders->FileHeader.NumberOfSections;
    DWORD oldProtect;
    WORD i;

    for (i = 0; i < numSections; i++) {
        DWORD characteristics = section[i].Characteristics;
        DWORD protect;

        BOOL executable = (characteristics & IMAGE_SCN_MEM_EXECUTE) != 0;
        BOOL readable = (characteristics & IMAGE_SCN_MEM_READ) != 0;
        BOOL writable = (characteristics & IMAGE_SCN_MEM_WRITE) != 0;

        if (executable && writable && readable)
            protect = PAGE_EXECUTE_READWRITE;
        else if (executable && readable)
            protect = PAGE_EXECUTE_READ;
        else if (executable)
            protect = PAGE_EXECUTE;
        else if (writable && readable)
            protect = PAGE_READWRITE;
        else if (readable)
            protect = PAGE_READONLY;
        else
            protect = PAGE_NOACCESS;

        KERNEL32$VirtualProtect(dst + section[i].VirtualAddress, section[i].Misc.VirtualSize != 0 ? section[i].Misc.VirtualSize : section[i].SizeOfRawData, protect, &oldProtect);
    }
}

/*
 * Port of process_tls_callbacks(): run the image's TLS callbacks (if any)
 * with DLL_PROCESS_ATTACH, the way ntdll would during a normal load.
 */
void RunTlsCallbacks(DLLDATA *data, char *dst) {
    IMAGE_DATA_DIRECTORY *tlsDir = GetDataDirectory(data, IMAGE_DIRECTORY_ENTRY_TLS);
    PIMAGE_TLS_DIRECTORY tls;
    PIMAGE_TLS_CALLBACK *callbacks;

    if (tlsDir->VirtualAddress == 0 || tlsDir->Size == 0) return;

    /* read the TLS directory from the *mapped* image: LoadDLL's relocation
       pass has already fixed AddressOfCallBacks up to our actual base */
    tls = (PIMAGE_TLS_DIRECTORY)(dst + tlsDir->VirtualAddress);
    if (tls->AddressOfCallBacks == 0) return;

    callbacks = (PIMAGE_TLS_CALLBACK *)tls->AddressOfCallBacks;
    while (*callbacks != NULL) {
        (*callbacks)((LPVOID)dst, DLL_PROCESS_ATTACH, NULL);
        callbacks++;
    }
}

/*
 * Port of erase_pe_headers(): zero the mapped DOS/NT headers so a memory
 * scan doesn't find an obvious "MZ" blob sitting in the process. Called
 * after the DLL's entry point returns: unlike the main loader's PE
 * processor, our DLL (veles.dll) walks its own mapped headers from DllMain
 * (FindResourceA etc.), so they must stay intact while it runs. We parse
 * the headers we need from the appended source image, not the mapped copy.
 */
void EraseHeaders(DLLDATA *data, char *dst) {
    SIZE_T headersSize = data->OptionalHeader->SizeOfHeaders;
    DWORD oldProtect = 0;
    SIZE_T i;

    if (dst == NULL || headersSize == 0) return;

    /* the header pages are RW from the allocation, but a section may share
       the first page; make sure we can write regardless */
    if (!KERNEL32$VirtualProtect(dst, headersSize, PAGE_READWRITE, &oldProtect)) return;

    /* no CRT in the PIC: zero it by hand */
    for (i = 0; i < headersSize; i++) dst[i] = 0;

    KERNEL32$VirtualProtect(dst, headersSize, oldProtect, &oldProtect);
}
