#!/bin/bash
# Mellanrum Memory Vault Deployment Script
# Automates the deployment of the decentralized memory vault with Autonomi 2.0

set -euo pipefail

# Configuration
PROJECT_NAME="mellanrum-memory-vault"
REPO_URL="https://github.com/mellanrum/mellanrum-memory-vault.git"
BRANCH="main"
INSTALL_DIR="./$PROJECT_NAME"
CONFIG_DIR="./config"
LOG_DIR="./logs"
REQUIRED_DISK_SPACE_GB=50
REQUIRED_RAM_GB=8

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check system requirements
echo -e "${YELLOW}Checking system requirements...${NC}"

# Check disk space
DISK_SPACE=$(df -BG / | awk 'NR==2 {print $4}' | tr -d 'G')
if [ "$DISK_SPACE" -lt "$REQUIRED_DISK_SPACE_GB" ]; then
    echo -e "${RED}Error: Insufficient disk space. Required: ${REQUIRED_DISK_SPACE_GB}GB, Available: ${DISK_SPACE}GB${NC}"
    exit 1
fi

# Check RAM
TOTAL_RAM=$(free -GB | awk '/^Mem:/ {print $2}' | tr -d 'GB')
if [ "$TOTAL_RAM" -lt "$REQUIRED_RAM_GB" ]; then
    echo -e "${RED}Error: Insufficient RAM. Required: ${REQUIRED_RAM_GB}GB, Available: ${TOTAL_RAM}GB${NC}"
    exit 1
fi

# Check required commands
REQUIRED_COMMANDS=("git" "docker" "docker-compose" "python3" "pip3")
for cmd in "${REQUIRED_COMMANDS[@]}"; do
    if ! command -v "$cmd" &> /dev/null; then
        echo -e "${RED}Error: Required command '$cmd' not found${NC}"
        exit 1
    fi
done

# Check docker is running
if ! docker info &> /dev/null; then
    echo -e "${RED}Error: Docker is not running${NC}"
    exit 1
fi

echo -e "${GREEN}System requirements satisfied${NC}"

# Create project directory
echo -e "${YELLOW}Creating project directory...${NC}"
mkdir -p "$INSTALL_DIR"
cd "$INSTALL_DIR"

# Clone repository or update if already exists
if [ -d ".git" ]; then
    echo -e "${YELLOW}Updating repository...${NC}"
    git pull origin "$BRANCH"
else
    echo -e "${YELLOW}Cloning repository...${NC}"
    git clone -b "$BRANCH" "$REPO_URL" .
fi

# Install Python dependencies
echo -e "${YELLOW}Installing Python dependencies...${NC}"
pip3 install -r requirements.txt

# Create configuration files
echo -e "${YELLOW}Creating configuration files...${NC}"
mkdir -p "$CONFIG_DIR" "$LOG_DIR"

# Create main configuration
cat > "$CONFIG_DIR/vault_config.json" << EOF
{
    "vault_name": "mellanrum-memory-vault",
    "nodes": [
        {"node_id": "antnode-001", "port": 8080},
        {"node_id": "antnode-002", "port": 8081},
        {"node_id": "antnode-003", "port": 8082}
    ],
    "backup": {
        "frequency": "daily",
        "retention": 30,
        "archive_layer": "decentralized"
    },
    "monitoring": {
        "interval_seconds": 300,
        "email_alerts": "admin@mellanrum.org"
    }
}
EOF

# Create Docker Compose for initial setup
cat > docker-compose.yml << EOF
version: '3.8'

services:
  falkordb:
    image: falkordb/falkordb:latest
    container_name: falkordb
    restart: unless-stopped
    ports:
      - "6379:6379"
    volumes:
      - ./data/falkordb:/data
    environment:
      - FALKORDB_ARGS=--appendonly yes
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 30s
      timeout: 10s
      retries: 3

  autonomi-init:
    image: autonomi/autonomi-init:latest
    container_name: autonomi-init
    restart: on-failure
    volumes:
      - ./data/antnodes:/data
      - /var/run/docker.sock:/var/run/docker.sock
    environment:
      - VAULT_NAME=mellanrum-memory-vault
      - NODE_COUNT=3
    depends_on:
      falkordb:
        condition: service_healthy

  backup-service:
    image: mellanrum/backup-service:latest
    container_name: backup-service
    restart: unless-stopped
    volumes:
      - ./data:/data
      - ./backups:/backups
      - ./config:/config
    environment:
      - VAULT_NAME=mellanrum-memory-vault
    depends_on:
      - falkordb

EOF

# Create Kubernetes deployment if running in cluster
if command -v kubectl &> /dev/null; then
    echo -e "${YELLOW}Creating Kubernetes deployment...${NC}"
    cat > k8s-deployment.yaml << EOF
apiVersion: apps/v1
kind: Deployment
metadata:
  name: mellanrum-memory-vault
spec:
  replicas: 1
  selector:
    matchLabels:
      app: mellanrum-memory-vault
  template:
    metadata:
      labels:
        app: mellanrum-memory-vault
    spec:
      containers:
      - name: falkordb
        image: falkordb/falkordb:latest
        ports:
        - containerPort: 6379
        volumeMounts:
        - mountPath: /data
          name: falkordb-data
        resources:
          requests:
            memory: "2Gi"
            cpu: "1"
          limits:
            memory: "4Gi"
            cpu: "2"
      - name: autonomi-init
        image: autonomi/autonomi-init:latest
        volumeMounts:
        - mountPath: /data
          name: antnode-data
        - mountPath: /var/run/docker.sock
          name: docker-sock
      volumes:
      - name: falkordb-data
        persistentVolumeClaim:
          claimName: falkordb-pvc
      - name: antnode-data
        persistentVolumeClaim:
          claimName: antnode-pvc
      - name: docker-sock
        hostPath:
          path: /var/run/docker.sock
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: falkordb-pvc
spec:
  accessModes:
    - ReadWriteOnce
  resources:
    requests:
      storage: 50Gi
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: antnode-pvc
spec:
  accessModes:
    - ReadWriteOnce
  resources:
    requests:
      storage: 100Gi
EOF
fi

# Initialize the vault
echo -e "${YELLOW}Initializing Mellanrum Memory Vault...${NC}"
python3 scripts/setup_autonomi_vault.py

# Set up monitoring
echo -e "${YELLOW}Setting up monitoring...${NC}"
chmod +x scripts/node_health_monitor.sh
./scripts/node_health_monitor.sh --install

# Start the services
echo -e "${YELLOW}Starting services...${NC}"
docker-compose up -d

# Wait for services to be ready
echo -e "${YELLOW}Waiting for services to initialize...${NC}"
sleep 30

# Verify deployment
echo -e "${YELLOW}Verifying deployment...${NC}"
if docker ps | grep -q "falkordb"; then
    echo -e "${GREEN}FalkorDB is running${NC}"
else
    echo -e "${RED}FalkorDB failed to start${NC}"
    exit 1
fi

if docker ps | grep -q "autonomi-init"; then
    echo -e "${GREEN}Autonomi initialization container is running${NC}"
else
    echo -e "${RED}Autonomi initialization failed${NC}"
    exit 1
fi

# Generate deployment report
cat > deployment_report.txt << EOF
Mellanrum Memory Vault Deployment Report
=========================================

Deployment Date: $(date)
Project: $PROJECT_NAME
Nodes Configured: 3
Storage Allocated: 150GB
Monitoring: Enabled (every 5 minutes)

Services Status:
- FalkorDB: Running ✅
- Autonomi Init: Running ✅
- Backup Service: Configured ✅

Next Steps:
1. Monitor node health: ./scripts/node_health_monitor.sh
2. Verify backups: python3 scripts/backup_falkordb.py
3. Check decentralized archive connectivity
4. Configure automated backup schedule

EOF

echo -e "${GREEN}Deployment completed successfully!${NC}"
echo -e "Report saved to: $INSTALL_DIR/deployment_report.txt"
echo -e "Please review the configuration in $CONFIG_DIR/vault_config.json"
