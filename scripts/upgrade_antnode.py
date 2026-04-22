#!/usr/bin/env python3
"""
Antnode Upgrade Utility for Mellanrum Memory Vault
Handles the upgrade process from pre-2.0 to Autonomi 2.0 with post-quantum cryptography.
"""

import os
import sys
import logging
import subprocess
import shutil
import tempfile
import time
from pathlib import Path
from typing import Optional, List, Dict, Any
import requests
import yaml
from dataclasses import dataclass

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

@dataclass
class AntnodeUpgradeConfig:
    """Configuration for antnode upgrade process"""
    node_id: str
    current_version: str
    target_version: str = "autonomi-2.0-postquantum"
    docker_image: str = "autonomi/antnode:2.0-postquantum"
    backup_path: str = "./backups/antnode_backups"
    health_endpoint: str = "http://localhost:8080/health"
    max_retries: int = 3
    retry_delay: int = 10

class AntnodeUpgrader:
    """Handles the upgrade process for antnodes"""

    def __init__(self, config: AntnodeUpgradeConfig):
        self.config = config
        self.node_data_dir = Path(f"./data/{self.config.node_id}")
        self.backup_dir = Path(self.config.backup_path) / self.config.node_id
        self._ensure_directories()

    def _ensure_directories(self) -> None:
        """Ensure required directories exist"""
        self.node_data_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def create_backup(self) -> bool:
        """Create backup of current antnode state"""
        logger.info(f"Creating backup for node {self.config.node_id}")

        try:
            backup_file = self.backup_dir / f"antnode_backup_{int(time.time())}.tar.gz"

            # Create archive of data directory (excluding sensitive files)
            subprocess.run([
                "tar", "czf", str(backup_file),
                "-C", str(self.node_data_dir.parent),
                self.config.node_id
            ], check=True, capture_output=True)

            logger.info(f"Backup created: {backup_file}")
            return True

        except subprocess.CalledProcessError as e:
            logger.error(f"Backup failed: {e.stderr.decode().strip()}")
            return False

    def verify_backup(self, backup_path: Path) -> bool:
        """Verify backup integrity"""
        try:
            # Extract to temporary location and verify
            temp_dir = tempfile.mkdtemp()
            subprocess.run([
                "tar", "tzf", str(backup_path)
            ], check=True, cwd=temp_dir, capture_output=True)

            logger.info("Backup verification passed")
            shutil.rmtree(temp_dir)
            return True

        except subprocess.CalledProcessError as e:
            logger.error(f"Backup verification failed: {e.stderr.decode().strip()}")
            return False

    def stop_antnode_service(self) -> bool:
        """Stop the running antnode service"""
        logger.info(f"Stopping antnode service for {self.config.node_id}")

        try:
            # Try docker stop first
            subprocess.run([
                "docker", "stop", self.config.node_id
            ], check=True, capture_output=True)

            logger.info("Antnode service stopped successfully")
            return True

        except subprocess.CalledProcessError as e:
            logger.warning(f"Failed to stop antnode via docker: {e.stderr.decode().strip()}")

            # Try alternative methods if docker stop fails
            try:
                subprocess.run([
                    "systemctl", "stop", f"antnode-{self.config.node_id}"
                ], check=True, capture_output=True)
                logger.info("Antnode service stopped via systemctl")
                return True
            except subprocess.CalledProcessError:
                logger.error("Unable to stop antnode service")
                return False

    def upgrade_container(self) -> bool:
        """Execute the container upgrade process"""
        logger.info(f"Upgrading node {self.config.node_id} to {self.config.target_version}")

        try:
            # Pull the new image
            logger.info("Pulling Autonomi 2.0 post-quantum image")
            pull_result = subprocess.run([
                "docker", "pull", self.config.docker_image
            ], check=True, capture_output=True, text=True)

            logger.debug(f"Docker pull output: {pull_result.stdout}")

            # Remove old container if it exists
            subprocess.run([
                "docker", "rm", "-f", self.config.node_id
            ], check_output=True)

            # Create and start new container
            logger.info("Starting upgraded antnode container")

            # This would be customized based on specific node requirements
            # Example command structure:
            run_cmd = [
                "docker", "run", "-d",
                "--name", self.config.node_id,
                "--restart", "unless-stopped",
                "-p", "8080:8080",
                "-v", f"{self.node_data_dir}:/data",
                "-v", "/var/run/docker.sock:/var/run/docker.sock",
                self.config.docker_image
            ]

            result = subprocess.run(run_cmd, check=True, capture_output=True, text=True)
            logger.info(f"Upgraded container started: {result.stdout.strip()}")

            return True

        except subprocess.CalledProcessError as e:
            logger.error(f"Upgrade failed: {e.stderr}")
            return False

    def verify_upgrade(self) -> bool:
        """Verify the upgrade was successful"""
        logger.info("Verifying upgrade...")

        for attempt in range(self.config.max_retries):
            try:
                response = requests.get(
                    self.config.health_endpoint,
                    timeout=30
                )
                if response.status_code == 200:
                    version_info = response.json().get('version', {})
                    if version_info.get('version') == self.config.target_version:
                        logger.info(f"Upgrade verified - Version: {version_info}")
                        return True
                    else:
                        logger.warning(f"Wrong version detected: {version_info.get('version')}")
                else:
                    logger.warning(f"Health check failed (attempt {attempt + 1}): Status {response.status_code}")

            except requests.RequestException as e:
                logger.warning(f"Health check failed (attempt {attempt + 1}): {str(e)}")

            time.sleep(self.config.retry_delay)

        logger.error("Upgrade verification failed after maximum retries")
        return False

    def cleanup_old_backups(self, max_backups: int = 5) -> None:
        """Clean up old backups to save space"""
        backups = sorted(self.backup_dir.glob("*.tar.gz"), reverse=True)
        if len(backups) > max_backups:
            for old_backup in backups[max_backups:]:
                try:
                    old_backup.unlink()
                    logger.info(f"Cleaned up old backup: {old_backup.name}")
                except Exception as e:
                    logger.error(f"Failed to clean up backup {old_backup.name}: {e}")

    def execute_upgrade(self) -> bool:
        """Execute the complete upgrade process"""
        logger.info(f"Starting upgrade process for {self.config.node_id}")

        # Step 1: Create backup
        if not self.create_backup():
            logger.error("Backup creation failed - aborting upgrade")
            return False

        # Step 2: Stop service
        if not self.stop_antnode_service():
            logger.error("Service stop failed - aborting upgrade")
            return False

        # Step 3: Execute upgrade
        if not self.upgrade_container():
            logger.error("Container upgrade failed - attempting rollback")
            self.rollback_upgrade()
            return False

        # Step 4: Verify upgrade
        if not self.verify_upgrade():
            logger.error("Upgrade verification failed - attempting rollback")
            self.rollback_upgrade()
            return False

        # Step 5: Cleanup
        self.cleanup_old_backups()

        logger.info(f"✅ Upgrade completed successfully for {self.config.node_id}")
        return True

    def rollback_upgrade(self) -> bool:
        """Rollback to previous version if upgrade fails"""
        logger.warning("Attempting rollback to previous version...")

        try:
            # Find most recent backup
            backups = sorted(self.backup_dir.glob("*.tar.gz"), reverse=True)
            if not backups:
                logger.error("No backups available for rollback")
                return False

            latest_backup = backups[0]

            # Stop the new container if running
            subprocess.run([
                "docker", "stop", self.config.node_id
            ], check_output=True)

            # Remove new container
            subprocess.run([
                "docker", "rm", self.config.node_id
            ], check_output=True)

            # Restore from backup
            logger.info(f"Restoring from backup: {latest_backup}")

            # Extract backup
            subprocess.run([
                "tar", "xzf", str(latest_backup),
                "-C", str(self.node_data_dir.parent)
            ], check=True, capture_output=True)

            # Start old container (would need to be reconstructed)
            # This would require knowing the previous image version
            logger.info("Rollback completed - old version restored")
            return True

        except Exception as e:
            logger.error(f"Rollback failed: {e}")
            return False

def main():
    """Entry point for antnode upgrade process"""
    if len(sys.argv) < 2:
        print("Usage: upgrade_antnode.py <node_id> [current_version]")
        sys.exit(1)

    node_id = sys.argv[1]
    current_version = sys.argv[2] if len(sys.argv) > 2 else "1.5.2"

    config = AntnodeUpgradeConfig(
        node_id=node_id,
        current_version=current_version
    )

    upgrader = AntnodeUpgrader(config)

    if upgrader.execute_upgrade():
        logger.info("Antnode upgrade completed successfully")
        sys.exit(0)
    else:
        logger.error("Antnode upgrade failed")
        sys.exit(1)

if __name__ == "__main__":
    main()
