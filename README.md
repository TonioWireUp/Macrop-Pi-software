# ⌨️ Macro-Pi Software

![Platform](https://img.shields.io/badge/Platform-Raspberry%20Pi%20Pico%20W-C51A4A?style=flat-square&logo=raspberrypi&logoColor=white)
![Language](https://img.shields.io/badge/Software-Python%20(Windows)-3776AB?style=flat-square&logo=python&logoColor=white)
![Feature](https://img.shields.io/badge/Updates-Wi--Fi%20OTA-2EA44F?style=flat-square)

Custom firmware and a companion Windows configurator for a wireless, battery-powered 10-key macropad with an OLED display and rotary encoder.

> [!NOTE]
> **Hardware Attribution & 3D Files**  
> The physical enclosure and layout are based on the [Macropad design by GJR22 (Gianni Ruiz) on Thingiverse](https://www.thingiverse.com/thing:5817044). The STL files are very well engineered—if you want to build your own unit, grab the 3D files there before flashing this firmware.
This repository contains AI generated code snippets

---

## ✨ Features

* **Wireless & Rechargeable:** Powered by a Li-Ion cell with integrated USB charging.
* **OLED Status Display:** Real-time layer, shortcut, and system info feedback on a 0.96" screen.
* **Over-The-Air (OTA) Updates:** After the initial USB flash, push new firmware updates wirelessly over Wi-Fi directly from the Windows Python utility.
* **Windows Companion App:** Configure keymaps and manage the device from your PC.

---

## 🛠️ Bill of Materials (BOM)

To replicate this exact build, you will need:

| Component | Quantity | Notes |
| :--- | :---: | :--- |
| **Raspberry Pi Pico W** | 1 | Required for wireless / Wi-Fi AP functionality |
| **Cherry MX Switches** | 10 | Or any MX-compatible mechanical switches |
| **SSD1306 OLED Display** | 1 | 0.96" I2C screen |
| **Digital Rotary Encoder** | 1 | With push-button support |
| **TP4056 Charger Module** | 1 | Lithium battery charging board |
| **Lithium-Ion Battery** | 1 | Single-cell (1S) Li-Ion / LiPo |
| **Schottky Diode** | 1 | Any standard Schottky diode (for power path protection) |
| **Power Switch** | 1 | Physical ON/OFF toggle/slide switch |
| **Misc.** | — | Hookup wire, solder, and patience |

> [!CAUTION]
> **Battery Safety:** Exercise caution when soldering and handling a charged Lithium-Ion cell. Avoid short circuits, reverse polarity, or puncturing the battery casing.

---

## 🚀 Getting Started & OTA Setup

### 1. Initial Flash
Flash the firmware onto the Raspberry Pi Pico W over **USB** for the first-time installation.

### 2. Connecting via Wi-Fi (OTA Mode)
Once the macropad is powered on and running:

1. Navigate to **`SYS INFO`** on the macropad's OLED menu.
2. Press **`K1`** to enable the built-in Wi-Fi Access Point (AP).
3. On your Windows PC, connect to the macropad's Wi-Fi network:
   * **Password:** `12345678`
4. Launch the Python companion script on your PC to configure keys or upload new firmware Over-The-Air.

---

## 📐 Schematics

*Wiring diagrams and schematics are currently in progress and will be added soon!*


Any suggestion are more than welcome!!
