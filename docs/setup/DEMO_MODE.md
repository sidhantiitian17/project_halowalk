# Demo Mode: run Halo Gateway in an emulated household

Demo Mode runs the real HALO controller, Linux CAKE and nftables against real TCP and UDP traffic inside network
namespaces that emulate a home: a laptop, the HALO gateway, a modem with a limited link and an ISP. Results are
**emulated** and are labelled that way.

Use Demo Mode when:

- `halo-gateway doctor` says **DEMO_ONLY** (for example, the Wi-Fi card cannot host a network), or
- you want to see **automatic capacity estimation** on a controlled, repeatable link-speed drop. Live mode also
  estimates capacity (from round-trip delay to public hosts), but that has not yet been validated on a real ISP.

Demo Mode changes kernel networking, so it runs **inside a virtual machine** by design. `halo-gateway demo` refuses to
run on a physical machine, and you should not override that on a laptop you rely on.

## What you need

- An Ubuntu 24.04 laptop with hardware virtualisation (KVM). Check: `ls /dev/kvm` should list the device.
- About 4 GB of free memory and 20 GB of free disk space.
- Internet access for the first download (Ubuntu cloud image, about 600 MB, and packages inside the VM).
- The release files `halo-gateway_0.9.0_amd64.deb` and `SHA256SUMS`.

## Tested path: QEMU/KVM with the Ubuntu 24.04 cloud image

These are the steps that were tested end to end on 2026-12-15 (Ubuntu 24.04 host, Ubuntu 24.04 cloud image, 4 vCPU,
4 GB RAM). Run them as your normal user, not as root, in an empty folder, for example `~/halo-demo`.

1. **Install the VM tools on the laptop:**

   ```sh
   sudo apt install qemu-system-x86 qemu-utils cloud-image-utils
   ```

   If QEMU later reports `Permission denied` for `/dev/kvm`, run `sudo usermod -aG kvm "$USER"`, then log out and in.

2. **Download the Ubuntu 24.04 cloud image and check it:**

   ```sh
   mkdir -p ~/halo-demo && cd ~/halo-demo
   wget https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img
   wget https://cloud-images.ubuntu.com/noble/current/SHA256SUMS
   sha256sum --ignore-missing -c SHA256SUMS      # expect: noble-server-cloudimg-amd64.img: OK
   ```

3. **Create a key and a first-boot configuration for the VM.** The key is new and only used for this VM.

   ```sh
   ssh-keygen -t ed25519 -N '' -f demo-key -C halo-demo
   cat > user-data <<EOF
   #cloud-config
   users:
     - name: halo
       sudo: ALL=(ALL) NOPASSWD:ALL
       shell: /bin/bash
       ssh_authorized_keys:
         - $(cat demo-key.pub)
   EOF
   printf 'instance-id: halo-demo\nlocal-hostname: halo-demo\n' > meta-data
   cloud-localds seed.iso user-data meta-data
   ```

   `user-data` now contains your new public key (a line starting with `ssh-ed25519`). Never put a private key in it.

4. **Create a disposable disk and start the VM.** The downloaded image is only read; all changes go to `demo.qcow2`.

   ```sh
   qemu-img create -f qcow2 -F qcow2 -b noble-server-cloudimg-amd64.img demo.qcow2 20G
   qemu-system-x86_64 -enable-kvm -cpu host -smp 4 -m 4096 -display none -daemonize -pidfile vm.pid \
     -drive file=demo.qcow2,if=virtio -drive file=seed.iso,if=virtio,format=raw,readonly=on \
     -netdev user,id=n0,hostfwd=tcp:127.0.0.1:2222-:22 -device virtio-net-pci,netdev=n0
   ```

   The VM reaches the internet through QEMU's own NAT. Your laptop's network settings are not changed. SSH into the VM
   is only reachable from this laptop (`127.0.0.1:2222`).

5. **Wait for the VM, then copy the release into it** (the first boot takes about a minute):

   ```sh
   SSH="ssh -p 2222 -i demo-key -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$PWD/known_hosts"
   until $SSH halo@127.0.0.1 true 2>/dev/null; do sleep 3; done
   $SSH halo@127.0.0.1 'cloud-init status --wait'
   scp -P 2222 -i demo-key -o UserKnownHostsFile=$PWD/known_hosts \
     /path/to/halo-gateway_0.9.0_amd64.deb /path/to/SHA256SUMS halo@127.0.0.1:
   ```

6. **Install Halo Gateway in the VM and check it:**

   ```sh
   $SSH halo@127.0.0.1 'sha256sum -c SHA256SUMS && sudo apt-get update && sudo apt-get install -y ./halo-gateway_0.9.0_amd64.deb'
   $SSH halo@127.0.0.1 'halo-gateway doctor'
   ```

   Expect `Verdict: DEMO_ONLY`. That is correct: a VM has no Wi-Fi card that can host a network. The last line says this
   is a virtual machine and to run `sudo halo-gateway demo`.

7. **Run Demo Mode.** Start with the quick run (one scenario, about one minute), then the full run (about 7 to 10
   minutes):

   ```sh
   $SSH halo@127.0.0.1 'sudo halo-gateway demo --stages S1:C3'
   $SSH halo@127.0.0.1 'sudo halo-gateway demo'
   ```

   The full run covers S1 (a call while a large download starts: no shaping, static CAKE and HALO), S2 (a capacity
   drop: static CAKE, cake-autorate and HALO), S4 (priority abuse and expiry), S6 (a bad change rolled back, the
   controller killed, SAFE state) and S7 (IPv6).

8. **Copy the results to your laptop:**

   ```sh
   $SSH halo@127.0.0.1 'sudo tar -C /opt/halo-gateway/app/demo/runs -c .' > demo-runs.tar
   mkdir -p demo-runs && tar -C demo-runs -xf demo-runs.tar
   ```

   Each run folder has `summary.md` (what ran and the main numbers), `report/report.md` (the per-criterion evaluation)
   and `report/per_run.csv`.

9. **Shut down and clean up:**

   ```sh
   $SSH halo@127.0.0.1 'sudo poweroff'
   rm -f demo.qcow2 seed.iso      # keep the cloud image if you want to run the demo again
   ```

## Reading the results

Each demo run is **one repetition** per selected arm, so the numbers are descriptive and vary from run to run. For
example, two quick runs (`S1:C3`) on the same laptop measured an added call latency p99 of 1.099 ms and 1.323 ms. The
registered multi-run results, with their statistics, are in [the evidence report](../evidence/EVIDENCE.md). Most M1-M12
criteria show **Pending** after a quick run because the scorer needs more scenarios and repetitions.

## Other virtualisation tools

Any Ubuntu 24.04 virtual machine with KVM should work the same way: install the `.deb` inside it and run
`sudo halo-gateway demo`. Only the QEMU/KVM path above has been tested. Multipass, VirtualBox and GNOME Boxes have
**not** been tested with this release.

In the tested run the seed image was built with `genisoimage -output seed.iso -volid cidata -joliet -rock user-data
meta-data`, which produces the same image as `cloud-localds seed.iso user-data meta-data`.
