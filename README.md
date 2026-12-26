# Sounding

Check before you trust.

A live dashboard for one unmanned boat. It tells a healthy sensor from one that has gone quiet, frozen or fallen behind. It runs on one machine with no internet.

## Measured results

Seconds from sending the fault command until the alert arrived, 10 runs each, as median / maximum.

| FAULT | SECONDS UNTIL ALERT | MISSED | FALSE ALERTS IN 10 MIN |
|---|---|---|---|
| Sensor silent | GPS 2.70 / 3.19, battery 2.62 / 2.95, IMU 0.69 / 0.87 | 0 of 30 | 0 |
| Value frozen | GPS 8.62 / 9.22, battery 28.28 / 29.05, IMU 1.05 / 1.24 | 0 of 30 | 0 |
| Burst of old readings | 10.19 / 10.35 from the start of a 10 s link drop; 0.19 / 0.34 from reconnecting | 0 of 10 | 0 |

Computer: AMD Ryzen 5 4600H laptop (12 threads, 4.8 GiB of memory available to Docker), Windows 11, Docker Desktop.
Raw files are in [docs/results/](docs/results/). No false alerts in one 10 minute run does not mean there will never be one.
