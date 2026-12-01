Macro-Pi Software
DISCLAIMER: This project is based on a model of macropad developed over Thingiverse. The project is question is https://www.thingiverse.com/thing:5817044 by GJR22 (Gianni Ruiz). 
I just decided to develop my own firmware version and programming app for windows. If you want to do the same check out the 3D files for this model and I suggest you use them because they are really well made.

My version consists of the following hardware
-Lithium ION battery (Beware of the riscs when handiling a charged cell) 
-TP4056 charger module
-Any kind of schottky diode
-Switch (for power)
-x10 cherry MX switches.
-SD1306 0.96" display# ⌨️ Macro-Pi Software

![Platform](https://img.shields.io/badge/Platform-Raspberry%20Pi%20Pico%20W-C51A4A?style=flat-square&logo=raspberrypi&logoColor=white)
![Language](https://img.shields.io/badge/Software-Python%20(Windows)-3776AB?style=flat-square&logo=python&logoColor=white)
![Feature](https://img.shields.io/badge/Updates-Wi--Fi%20OTA-2EA44F?style=flat-square)

Custom firmware and a companion Windows configurator for a wireless, battery-powered 10-key macropad with an OLED display and rotary encoder.

> [!NOTE]
> **Hardware Attribution & 3D Files**  
> The physical enclosure and layout are based on the [Macropad design by GJR22 (Gianni Ruiz) on Thingiverse](https://www.thingiverse.com/thing:5817044). The STL files are very well engineered—if you want to build your own unit, grab the 3D files there before flashing this firmware.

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
-Digital Encoder
-Raspberry Pi pico W
-a bunch of wire and patient

In this repository you'll find the firmware for the pico as well as the python software to controll it and programm it via OTA. YES OTA, once you flash for the first time the firmware via USB you can use the python 
script to upload a new firmware. 

A bit of a guide on how to use the python software, go in the SYS INFO on the device, press K1 which enables WiFi AP, connect to its wifi (Password is: 12345678) and then use the software on you pc.

Schematics coming soon!
