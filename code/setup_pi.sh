#!/bin/bash
# One-time Raspberry Pi 5 setup for the crab robot (Raspberry Pi OS 64-bit, Wi-Fi already set
# up in Imager). It needs only the Pi, so it can run before the kit is built: bench-test.md
# step 1b then tries the pad and the phones against a pretend robot. (Freenove's tutorial has its
# own setup, which turns the camera on. Do that one too when you build the kit.)
# Run on the Pi from this folder:  bash setup_pi.sh
set -e
sudo apt update
sudo apt install -y python3-aiohttp python3-evdev python3-gpiozero python3-lgpio python3-pil bluez i2c-tools rsync
sudo apt install -y python3-pytest python3-hypothesis   # for the program's own tests, which bench-test.md step 1b runs here
sudo apt install -y --no-install-recommends python3-picamera2
sudo apt install -y python3-libgpiod    # the ultrasonic sensor. Its version 2, from Debian Trixie on, is what the program needs
sudo apt install -y python3-dbus        # to ask the pad, over Bluetooth, whether it is still there

# I2C on, and at 400 kHz: sending all the servo angles then takes about 3 ms instead of 12.
sudo raspi-config nonint do_i2c 0
CFG=/boot/firmware/config.txt
if ! grep -qxF "dtparam=i2c_arm_baudrate=400000" "$CFG"; then
  printf '\n[all]\ndtparam=i2c_arm_baudrate=400000\n' | sudo tee -a "$CFG" >/dev/null
fi

# Wi-Fi power saving makes the radio nap between packets, and the sticks then feel laggy. Turn it off.
sudo tee /etc/NetworkManager/conf.d/wifi-powersave-off.conf >/dev/null <<'NM'
[connection]
wifi.powersave = 2
NM

# A bench command such as `pose` holds the servos for as long as it runs. If the Wi-Fi goes while one runs
# over ssh, the Pi would not notice for hours. Ask the other end every 4 s: with 3 unanswered, the connection
# is closed at the next (16 s), which ends the command, and that lets go of the servos.
sudo tee /etc/ssh/sshd_config.d/10-crab-robot.conf >/dev/null <<'SSH'
ClientAliveInterval 4
ClientAliveCountMax 3
SSH

# Let this user reach the servo boards, the pins, the game pad and the camera without sudo.
sudo usermod -aG i2c,gpio,input,video "$USER"

# Install the robot program as a service: it restarts if it stops, and lets go of the servos whenever
# it ends. It is NOT switched on here. A robot fresh from setup has passed no check yet, so step 9 of
# bench-test.md switches it on.
sed "s#__DIR__#$(pwd)#g; s#__USER__#$USER#g" crab-robot.service | sudo tee /etc/systemd/system/crab-robot.service >/dev/null
sudo systemctl daemon-reload

echo "Done. Reboot, then go through bench-test.md, starting at step 1b."
echo "The robot program is not switched on yet. Step 9 does it:  sudo systemctl enable --now crab-robot"
echo "After that the app is at http://$(hostname).local   Its log: journalctl -u crab-robot -f"
echo "Bench commands need the program stopped:  sudo systemctl stop crab-robot"
# Last, a PIN for the phone app, so that not everyone on the Wi-Fi can drive the robot or watch its camera.
python3 -m crab pin
