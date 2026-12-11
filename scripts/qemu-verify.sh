#!/usr/bin/env bash
# qemu-verify.sh — QEMU proof-of-life + on-target verification for qnx-trace-view.
#
# What it does, in order:
#   1. Checks the QNX toolchain is available (qcc, mkqnximage, qemu-system-x86_64,
#      ssh, scp) and the SDP environment is sourced.
#   2. Builds the QEMU image in ~/qnxvm (mkqnximage, stock image) and adds the
#      sshd-auth snippets so the guest accepts SSH, then rebuilds.
#   3. Cross-compiles the two sample programs (calls scripts/build-qnx.sh).
#   4. Boots QNX 8.0 under QEMU (user-mode networking, host 2222 -> guest 22),
#      waits for the boot prompt, and applies the stock-sshd fix on the
#      guest console (UsePAM no — the stock sshd crashes at every boot;
#      this is expected, see the trace-lens codelab).
#   5. Verifies SSH: `ssh -p 2222 root@localhost uname -a` (expect
#      "QNX noname 8.0.0 ... x86_64") and saves the boot log to
#      evidence/qemu-boot.log.
#   6. Copies both sample binaries to the target, runs each, and saves the
#      output (done: missed=N counter=M) to evidence/rt-demo-run.log.
#   7. Captures a real slog2 log on the target (qnx/capture-slog2.sh),
#      copies it to evidence/slog2-capture.log, and analyses it with
#      qnx-trace-view, saving the summary to evidence/slog2-analysis.txt.
#
# Usage (run on the Linux host — WSL2 Ubuntu 22.04 on the Windows 11 laptop):
#   bash scripts/qemu-verify.sh [--rebuild] [--skip-boot] [--skip-build]
#     --rebuild    rebuild the QEMU image from scratch (deletes ~/qnxvm)
#     --skip-boot  do NOT boot QEMU; assume it is already running with SSH
#                  fixed (use after a manual boot, or a previous run)
#     --skip-build do NOT (re)build the image; reuse ~/qnxvm as-is
#
# Exit code: 0 = every check passed and all evidence files written.
# Non-zero = the failing step is printed; QEMU is left running only if
# --skip-boot was given, otherwise it is stopped (see the failure message).
#
# UNTESTED on a real QNX host — this script was written on a machine with no
# QNX toolchain (qcc/mkqnximage/qemu all absent) from the proven trace-lens
# codelab workflow (https://masboyalexandria.github.io/qnx-trace-lens/codelab.html).
# Run it on the laptop with the SDP installed; if a step fails, the script
# says which one and what to do — it never fakes a passing result.
#
# QEMU timings: QEMU without KVM emulates the CPU in software. Do NOT treat
# the measured missed=N numbers as real-time measurements — compare buggy vs
# fixed on the same setup only.

set -euo pipefail

# ---------------------------------------------------------------- settings
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VM_DIR="${QNXVM_DIR:-$HOME/qnxvm}"
EVIDENCE_DIR="$REPO_ROOT/evidence"
SSH_PORT="${QNX_SSH_PORT:-2222}"
SSH_HOST="root@localhost"
SSH_OPTS=(-o StrictHostKeyChecking=accept-new -o ConnectTimeout=5
          -o BatchMode=yes)
BOOT_TIMEOUT="${QNX_BOOT_TIMEOUT:-120}"   # seconds to wait for the "#" prompt
SSH_RETRIES="${QNX_SSH_RETRIES:-12}"
REBUILD=0
SKIP_BOOT=0
SKIP_BUILD=0

for arg in "$@"; do
    case "$arg" in
        --rebuild)   REBUILD=1 ;;
        --skip-boot) SKIP_BOOT=1 ;;
        --skip-build) SKIP_BUILD=1 ;;
        -h|--help)
            sed -n '2,30p' "${BASH_SOURCE[0]}"
            exit 0 ;;
        *) echo "error: unknown option: $arg (try --help)" >&2; exit 2 ;;
    esac
done

log() { printf '[qemu-verify] %s\n' "$*"; }
fail() { printf '[qemu-verify] ERROR: %s\n' "$*" >&2; exit 1; }

mkdir -p "$EVIDENCE_DIR"

# ------------------------------------------------------- 1. prerequisites
log "checking prerequisites..."
for cmd in qcc mkqnximage qemu-system-x86_64 ssh scp; do
    command -v "$cmd" >/dev/null 2>&1 \
        || fail "$cmd not found — run: source ~/qnx800/qnxsdp-env.sh (and sudo apt install -y qemu-system-x86)"
done
[ -f "$HOME/.ssh/id_ed25519.pub" ] \
    || fail "no SSH key at ~/.ssh/id_ed25519.pub — run: ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519"
log "prerequisites OK"

# ------------------------------------------------------- 2. build the image
if [ "$SKIP_BUILD" -eq 0 ]; then
    if [ "$REBUILD" -eq 1 ]; then
        log "removing old image dir $VM_DIR (--rebuild)"
        rm -rf "$VM_DIR"
    fi
    if [ ! -f "$VM_DIR/output/ifs.bin" ]; then
        log "building QEMU image in $VM_DIR (first build takes a few minutes)..."
        mkdir -p "$VM_DIR"
        cd "$VM_DIR"
        mkqnximage --type=qemu --arch=x86_64 \
            --ssh-ident="$HOME/.ssh/id_ed25519.pub" --build
    else
        log "reusing existing image in $VM_DIR"
        cd "$VM_DIR"
    fi

    # The stock image cannot accept SSH until sshd-auth is included.
    # (trace-lens codelab, Step 3 — verified against the live codelab page.)
    log "adding sshd-auth snippets (idempotent)..."
    mkdir -p local/snippets
    grep -q "procmgr_symlink /system/bin/sshd-auth /usr/libexec/sshd-auth" \
        local/snippets/ifs_env.custom 2>/dev/null || cat >> local/snippets/ifs_env.custom <<'EOF'
procmgr_symlink /system/bin/sshd-session /usr/libexec/sshd-session
procmgr_symlink /system/bin/sshd-auth /usr/libexec/sshd-auth
EOF
    grep -q "bin/sshd-auth=usr/libexec/sshd-auth" \
        local/snippets/system_files.custom 2>/dev/null || cat >> local/snippets/system_files.custom <<'EOF'
bin/sshd-auth=usr/libexec/sshd-auth
EOF
    log "rebuilding image with sshd-auth..."
    mkqnximage --build
    ls -l output/ifs.bin output/disk-qemu.vmdk
    grep -q sshd-auth output/build/system.build output/build/ifs.build \
        || fail "sshd-auth not in the built image — check local/snippets/*.custom and rebuild"
    log "image built: output/ifs.bin + output/disk-qemu.vmdk"
else
    log "skipping image build (--skip-build)"
    cd "$VM_DIR"
fi

# ------------------------------------------- 3. cross-compile the samples
log "cross-compiling the sample programs..."
bash "$REPO_ROOT/scripts/build-qnx.sh"
[ -x "$REPO_ROOT/build/rt_demo_buggy" ] && [ -x "$REPO_ROOT/build/rt_demo_fixed" ] \
    || fail "sample binaries missing after build-qnx.sh"

# ------------------------------------------------------- 4. boot QEMU
QEMU_PID_FILE="$VM_DIR/output/qemu.pid"
BOOT_LOG="$EVIDENCE_DIR/qemu-boot.log"

qemu_running() { [ -f "$QEMU_PID_FILE" ] && kill -0 "$(cat "$QEMU_PID_FILE")" 2>/dev/null; }

if [ "$SKIP_BOOT" -eq 1 ]; then
    log "skipping boot (--skip-boot); assuming QEMU is already running"
    qemu_running || log "WARNING: no QEMU pid found — is the guest actually running?"
else
    if qemu_running; then
        log "QEMU already running (pid $(cat "$QEMU_PID_FILE")) — reusing it"
    else
        # Clear a stale host key: rebuilding the image creates new host keys.
        ssh-keygen -R "[localhost]:$SSH_PORT" 2>/dev/null || true
        : > "$BOOT_LOG"
        log "booting QNX 8.0 under QEMU (log: $BOOT_LOG)..."
        # Serial console goes to a FIFO so this script can type the sshd
        # fix at the guest prompt; output is teed to the boot log.
        CONSOLE_FIFO="$VM_DIR/console.fifo"
        rm -f "$CONSOLE_FIFO"; mkfifo "$CONSOLE_FIFO"
        # Keep the FIFO open for writing for the life of the script.
        exec 9>"$CONSOLE_FIFO"
        qemu-system-x86_64 -smp 2 --cpu max -m 1G \
            -drive file=output/disk-qemu.vmdk,if=ide,id=drv0 \
            -netdev user,id=net0,hostfwd=tcp::"$SSH_PORT"-:22 \
            -device virtio-net-pci,netdev=net0,mac=52:54:00:ff:98:86 \
            -pidfile output/qemu.pid \
            -nographic -kernel output/ifs.bin -serial mon:stdio \
            -object rng-random,filename=/dev/urandom,id=rng0 \
            -device virtio-rng-pci,rng=rng0 \
            < "$CONSOLE_FIFO" > "$BOOT_LOG" 2>&1 &
        QEMU_PID=$!
        log "QEMU pid $QEMU_PID — waiting for the boot prompt (up to ${BOOT_TIMEOUT}s)..."
        waited=0
        until grep -Eq '^# ?$' "$BOOT_LOG" 2>/dev/null; do
            sleep 2; waited=$((waited + 2))
            if [ "$waited" -ge "$BOOT_TIMEOUT" ]; then
                kill "$QEMU_PID" 2>/dev/null || true
                fail "no boot prompt in $BOOT_LOG after ${BOOT_TIMEOUT}s — see the log"
            fi
            qemu_running || fail "QEMU exited early — see $BOOT_LOG"
        done
        log "boot prompt seen (boot log saved to $BOOT_LOG)"
        # NOTE: "Memory fault (core dumped)" after "Starting sshd" is
        # EXPECTED — the stock sshd crashes at every boot. The fix below
        # starts sshd with UsePAM no, which stops the crash.
        sleep 2
        log "applying the stock-sshd fix on the guest console (UsePAM no)..."
        {
            printf '%s\n' 'cat > /data/home/root/sshd_nopam.conf <<EOF'
            printf '%s\n' 'HostKey /data/var/ssh/ssh_host_ed25519_key'
            printf '%s\n' 'UsePAM no'
            printf '%s\n' 'PasswordAuthentication no'
            printf '%s\n' 'PidFile none'
            printf '%s\n' 'AuthorizedKeysFile .ssh/authorized_keys'
            printf '%s\n' 'Subsystem sftp /system/bin/sftp-server'
            printf '%s\n' 'SshdSessionPath /system/bin/sshd-session'
            printf '%s\n' 'PermitUserEnvironment yes'
            printf '%s\n' 'EOF'
            printf '%s\n' 'cat > /data/home/root/.ssh/environment <<EOF'
            printf '%s\n' 'PATH=/proc/boot:/system/bin'
            printf '%s\n' 'EOF'
            printf '%s\n' 'chmod 600 /data/home/root/.ssh/environment'
            printf '%s\n' 'cat > /data/home/root/start_ssh.sh <<EOF'
            printf '%s\n' '/system/bin/sshd -D -e -f /data/home/root/sshd_nopam.conf > /tmp/sshd.log 2>&1 &'
            printf '%s\n' 'EOF'
            printf '%s\n' 'sh /data/home/root/start_ssh.sh'
            sleep 3
        } >&9
        log "sshd fix sent to the console"
    fi
fi

# ------------------------------------------------------- 5. verify SSH
log "waiting for SSH on port $SSH_PORT..."
ok=0
for i in $(seq 1 "$SSH_RETRIES"); do
    if ssh "${SSH_OPTS[@]}" -p "$SSH_PORT" "$SSH_HOST" 'uname -a' \
            > "$EVIDENCE_DIR/uname.txt" 2>/dev/null; then
        ok=1; break
    fi
    log "  SSH attempt $i/$SSH_RETRIES not ready yet..."
    sleep 5
done
[ "$ok" -eq 1 ] || {
    cat <<'EOF' >&2
[qemu-verify] ERROR: SSH did not come up. The guest is probably running but
  sshd is not. Fix it by hand, then re-run with --skip-boot:
    1. Attach to the QEMU console (if this script booted it, stop it first:
       kill $(cat ~/qnxvm/output/qemu.pid), then run ~/qnxvm/run.sh
       — or boot with: qemu-system-x86_64 -smp 2 --cpu max -m 1G
       -drive file=output/disk-qemu.vmdk,if=ide,id=drv0
       -netdev user,id=net0,hostfwd=tcp::2222-:22
       -device virtio-net-pci,netdev=net0 -pidfile output/qemu.pid
       -nographic -kernel output/ifs.bin -serial mon:stdio)
    2. At the "#" prompt, paste the sshd_nopam.conf block from
       docs/codelab.md Step 6 (or the fix in this script, Step 4),
       then: sh /data/home/root/start_ssh.sh
    3. Re-run: bash scripts/qemu-verify.sh --skip-boot --skip-build
  See the boot log at evidence/qemu-boot.log for what the guest printed.
EOF
    exit 1
}
log "SSH OK: $(cat "$EVIDENCE_DIR/uname.txt")"
{ echo "=== uname -a (via ssh -p $SSH_PORT root@localhost) ===";
  cat "$EVIDENCE_DIR/uname.txt"; } >> "$BOOT_LOG"

# ------------------------------------------- 6. run the samples on target
log "copying sample binaries to the target..."
scp "${SSH_OPTS[@]}" -P "$SSH_PORT" \
    "$REPO_ROOT/build/rt_demo_buggy" "$REPO_ROOT/build/rt_demo_fixed" \
    "$SSH_HOST:/tmp/" \
    || fail "scp of the sample binaries failed"

log "running buggy then fixed on the target (each takes ~2 seconds)..."
{
    echo "=== rt_demo_buggy (on QNX 8.0 / QEMU) ==="
    ssh "${SSH_OPTS[@]}" -p "$SSH_PORT" "$SSH_HOST" '/tmp/rt_demo_buggy'
    echo "=== rt_demo_fixed (on QNX 8.0 / QEMU) ==="
    ssh "${SSH_OPTS[@]}" -p "$SSH_PORT" "$SSH_HOST" '/tmp/rt_demo_fixed'
} | tee "$EVIDENCE_DIR/rt-demo-run.log"
log "run output saved to evidence/rt-demo-run.log"
log "NOTE: report the missed=N numbers from that file as measured —"
log "      do not quote any other project's numbers as ours."

# ------------------------------------------- 7. real slog2 capture
log "capturing a real slog2 log on the target..."
ssh "${SSH_OPTS[@]}" -p "$SSH_PORT" "$SSH_HOST" \
    'sh /tmp/capture-slog2.sh /tmp/slog2-capture.log' \
    || {
        scp "${SSH_OPTS[@]}" -P "$SSH_PORT" \
            "$REPO_ROOT/qnx/capture-slog2.sh" "$SSH_HOST:/tmp/" \
            || fail "could not copy capture-slog2.sh to the target"
        ssh "${SSH_OPTS[@]}" -p "$SSH_PORT" "$SSH_HOST" \
            'sh /tmp/capture-slog2.sh /tmp/slog2-capture.log' \
            || fail "slog2 capture failed on the target"
    }
scp "${SSH_OPTS[@]}" -P "$SSH_PORT" \
    "$SSH_HOST:/tmp/slog2-capture.log" "$EVIDENCE_DIR/slog2-capture.log" \
    || fail "could not copy the capture back to the host"
log "real capture saved to evidence/slog2-capture.log"

log "analysing the real capture with qnx-trace-view..."
(cd "$REPO_ROOT" && python3 -m qnx_trace_view \
    "$EVIDENCE_DIR/slog2-capture.log" --format slog2) \
    | tee "$EVIDENCE_DIR/slog2-analysis.txt" \
    || fail "qnx-trace-view failed on the real capture"
log "analysis saved to evidence/slog2-analysis.txt"

# ------------------------------------------------------- done
log "ALL DONE."
log "  evidence/qemu-boot.log       — full QEMU serial boot log + uname -a"
log "  evidence/rt-demo-run.log     — buggy vs fixed output on the target"
log "  evidence/slog2-capture.log   — real slog2 capture from the target"
log "  evidence/slog2-analysis.txt  — qnx-trace-view summary of the capture"
log "QEMU is still running (pid $(cat "$QEMU_PID_FILE" 2>/dev/null || echo '?'))."
log "Stop it with: kill \$(cat $VM_DIR/output/qemu.pid)"
log "Next: fill the TBD numbers in docs/codelab.md and demo/video-script.md"
log "from these files, then record the demo video."
