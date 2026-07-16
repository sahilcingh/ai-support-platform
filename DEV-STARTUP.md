# Dev Startup Guide

Follow these steps every time you open this project after a restart.

---

## 1. Start Docker Desktop
Open Docker Desktop from the Start menu and wait until it says **"Engine running"** in the bottom left.

---

## 2. Start all infrastructure containers
```powershell
cd "D:\New folder\infra"
docker compose up -d
```

Wait ~15 seconds, then verify everything is healthy:
```powershell
docker compose ps
```
All containers should show **Up**. Key services:
| Container | Port | Purpose |
|---|---|---|
| aishield-postgres | 5433 | Database (NOT 5432 — local PostgreSQL owns that) |
| aishield-redis | 6379 | JWT blocklist / cache |
| aishield-mongodb | 27017 | Chat logs |
| aishield-kafka | 9092 | Async event queue |
| aishield-ollama | 11434 | Local AI embeddings |

---

## 3. Verify the Ollama model is still loaded
```powershell
docker exec aishield-ollama ollama list
```
You should see `nomic-embed-text:latest`. If the list is empty (rare, happens if the volume was wiped):
```powershell
docker exec aishield-ollama ollama pull nomic-embed-text
```

---

## 4. Start whichever service(s) you are working on

Open a **separate terminal per service** (they run simultaneously):

**Auth Service** (port 8081):
```powershell
cd "D:\New folder"
mvn spring-boot:run -pl auth-service
```

**Ingestion Service** (port 8082):
```powershell
cd "D:\New folder"
mvn spring-boot:run -pl ingestion-service
```

Wait for `Started XxxServiceApplication` in each terminal before testing.

---

## 5. If IntelliJ shows red errors after reopening
Right-click any `pom.xml` → **Maven** → **Sync Project**  
Also check: **Settings → Build → Compiler → Annotation Processors → Enable annotation processing** is ticked.

---

## Quick health checks
```powershell
# Is auth-service up?
Invoke-RestMethod http://localhost:8081/actuator/health

# Is ingestion-service up?
Invoke-RestMethod http://localhost:8082/actuator/health

# Is Ollama responding?
Invoke-RestMethod http://localhost:11434/api/tags
```

---

## Stopping everything cleanly
```powershell
# Stop Docker containers (keeps data)
cd "D:\New folder\infra"
docker compose stop

# Kill any running Spring Boot services
Get-Process java | Stop-Process -Force
```
