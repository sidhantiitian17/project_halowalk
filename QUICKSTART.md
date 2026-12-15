# Halo Gateway quick start

Halo Gateway runs HALO (Household Adaptive Link Orchestration), the adaptive QoS engine built for Case Study 3, on an Ubuntu laptop that becomes a Wi-Fi gateway. Phones, TVs and other laptops join its network, and Halo
keeps calls and games smooth while downloads run, using Linux CAKE shaping and an adaptive controller.

## What you need

- A laptop running **Ubuntu 24.04 LTS (amd64)**, and its administrator password.
- Internet on that laptop, over Wi-Fi or Ethernet.
- A Wi-Fi card that can host a network while staying connected (or an Ethernet uplink). The setup checks this.
- A phone or another device to join the network.

## 1. Install

```sh
curl -fsSL https://raw.githubusercontent.com/sidhantiitian17/project_halowalk/main/install.sh | bash
```

Or download `halo-gateway_amd64.deb` from the
[latest release](https://github.com/sidhantiitian17/project_halowalk/releases/latest), double-click it and press
**Install** in App Center. Installing changes no network settings.

## 2. Set up and start

1. Open **Halo Gateway** from the app grid. A terminal asks for your password, then the setup opens in your browser.
2. **Check this laptop:** every row should say *Passed*. If the verdict is *Demo only*, see step 6.
3. **Internet connection:** keep the detected connection.
4. **Speed and mode:** enter your internet plan speed in Mbit/s and keep **HALO** mode.
5. **Review changes:** read the list of temporary changes, tick **I approve**, press **Start gateway**.
6. **Start:** when it says *Halo Gateway is running*, press **Open the dashboard**.

## 3. Connect a device

On your phone, join **HALO-Walk-WiFi**. The dashboard's **Gateway** page shows the password and a QR code to scan.
Within a few seconds the phone appears on the **Devices** page.

## 4. See QoS working

1. On the phone, start a video call. On another device on HALO-Walk-WiFi, start a large download.
2. On the **Gateway** page, switch to **Static** for a minute, then back to **HALO**, and compare how the call feels
   and what the **Queues** page shows. (Each switch interrupts traffic for a few seconds.)
3. Prioritise the phone or the call for a few minutes and watch the countdown.
4. If a flow is labelled wrong, correct it with an override.
5. Press **Export results** to save a zip of the run.

The **How Halo works (3D)** link in the dashboard sidebar explains what Halo does.

## 5. Stop and uninstall

- Stop: press **Stop gateway**, or run `sudo halo-gateway stop`. Your network settings are restored and verified.
- Uninstall: `sudo apt remove halo-gateway` (or `purge` to also delete saved runs).

## 6. No compatible Wi-Fi card?

Run **Demo Mode** in an Ubuntu 24.04 virtual machine: install the same package there and run
`sudo halo-gateway demo`. It plays a scripted household on an emulated network and writes a report. It is labelled
as emulated everywhere. Guide: [docs/setup/DEMO_MODE.md](docs/setup/DEMO_MODE.md).

## Useful commands

```sh
halo-gateway doctor          # check this laptop, changes nothing
sudo halo-gateway setup      # the guided setup (same as the app-grid launcher)
halo-gateway status          # is the gateway running?
sudo halo-gateway stop       # stop and restore the network
```
