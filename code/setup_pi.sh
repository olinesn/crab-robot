#!/bin/bash
# One-time Raspberry Pi 5 setup for the crab robot (Raspberry Pi OS 64-bit, Wi-Fi already set
# up in Imager). Build and test the kit with Freenove's own tutorial first: its setup turns the
# camera on, and its servo.py holds the servos in place while you fit the legs.
# Run on the Pi from this folder:  bash setup_pi.sh
set -e
sudo apt update
sudo apt install -y python3-aiohttp python3-evdev python3-gpiozero python3-lgpio bluez i2c-tools
sudo apt install -y --no-install-recommends python3-picamera2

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

# Let this user reach the servo boards, the pins, the game pad and the camera without sudo.
sudo usermod -aG i2c,gpio,input,video "$USER"

# Start the robot program at boot, restart it if it stops, let go of the servos whenever it ends.
sed "s#__DIR__#$(pwd)#g; s#__USER__#$USER#g" crab-robot.service | sudo tee /etc/systemd/system/crab-robot.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable crab-robot
echo "Done. Reboot, then open http://$(hostname).local on a phone on the same Wi-Fi."
echo "Its log: journalctl -u crab-robot -f     Before bench commands: sudo systemctl stop crab-robot"
