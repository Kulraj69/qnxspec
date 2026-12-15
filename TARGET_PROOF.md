# QNX 8 target proof

Status: NOT YET OBTAINED.

The claim that this tool targets QNX 8 rests on the QNX SDP 8.0 toolchain consuming its
output. Until the commands below have actually run and their output recorded here, the tool
is a host-side validator and generator only, and the QNX-target claim is not made.

Planned proof, to be run once SDP 8.0 is installed:

    qcc -Vgcc_ntoaarch64le -o hello hello.c
    file hello                       # expect: ELF 64-bit LSB, ARM aarch64
    mkifs -v build/buildfile image.ifs
    file image.ifs

What each line proves is written next to it when it runs.
