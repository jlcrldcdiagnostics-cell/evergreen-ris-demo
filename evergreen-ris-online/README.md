---
title: Evergreen RIS Demo
emoji: 🩻
colorFrom: green
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
---

# Evergreen RIS - online demo

X-ray + ultrasound Radiology Information System (charging, worklists, report editor, PDF results, reports).
This is the **online demo build**: sample data only, machine ports / SMS / folder watching are switched off,
and the data resets every 12 hours.

Demo sign-in (also shown on the login page): `admin` / `demo1234`, `xray` / `demo1234`, `cashier` / `demo1234`.

**Never enter real patient information in the public demo.**

## Run it on your own PC
    python cloud.py          # then open http://localhost:7860

## Put it online for free
See `DEPLOY-FREE.txt`.
