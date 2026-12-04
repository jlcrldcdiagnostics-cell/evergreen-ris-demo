services:
  - type: web
    name: evergreen-ris-demo
    runtime: docker
    rootDir: evergreen-ris-online
    plan: free
    healthCheckPath: /api/ping
    envVars:
      - key: DEMO_ADMIN_PASSWORD
        value: demo1234
      - key: DEMO_RESET_HOURS
        value: "12"
