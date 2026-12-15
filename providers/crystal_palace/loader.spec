# Crystal Palace linker spec for Veles DLL shellcode output.
# provider.py passes %PIC_OBJECT as the MinGW COFF object built by this package's Makefile.

x64:
    load %PIC_OBJECT
        make pic +gofirst
 
        dfr "resolve" "ror13"
        mergelib "libtcg.x64.zip"
 
        push $DLL
            link "my_data"
 
        export
