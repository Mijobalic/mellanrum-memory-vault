#!/usr/bin/env python3
"""
FalkorDB Backup Utility for Mellanrum Memory Vault
Handles automated backups of the FalkorDB memory graph to decentralized storage.
"""

import os
import sys
import logging
import subprocess
import shutil
import tempfile
from pathlib import Path
from datetime import datetime
import hashlib
import json
from typing import Optional, Dict, Any

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class FalkorDBBackup:
    """Handles backup and restore operations for FalkorDB"""

    def __init__(self, db_path: str = "./mellanrum_falkordb", backup_dir: str = "./backups"):
        self.db_path = Path(db_path)
        self.backup_dir = Path(backup_dir)
        self._ensure_paths()

    def _ensure_paths(self) -> None:
        """Ensure required directories exist"""
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        if not self.db_path.exists():
            raise FileNotFoundError(f"FalkorDB database path not found: {self.db_path}")

    def create_backup(self, backup_name: Optional[str] = None) -> str:
        """
        Create a backup of the FalkorDB database
        Returns the path to the created backup
        """
        if not backup_name:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_name = f"falkordb_backup_{timestamp}"

        backup_path = self.backup_dir / backup_name
        temp_backup = tempfile.mkdtemp()

        try:
            logger.info(f"Creating backup: {backup_name}")

            # Use FalkorDB's built-in backup command if available
            try:
                # Try FalkorDB CLI backup
                result = subprocess.run(
                    ["redis-cli", "--rdb", str(backup_path)],
                    cwd=self.db_path.parent,
                    capture_output=True,
                    text=True,
                    check=True
                )
                logger.info(f"FalkorDB CLI backup completed: {result.stdout}")
            except (subprocess.CalledProcessError, FileNotFoundError):
                # Fallback to directory copy
                logger.warning("FalkorDB CLI not available, using directory copy")
                shutil.copytree(self.db_path, backup_path)

            # Create metadata file
            self._create_backup_metadata(backup_path, backup_name)

            logger.info(f"Backup completed successfully: {backup_path}")
            return str(backup_path)

        except Exception as e:
            logger.error(f"Backup failed: {str(e)}")
            shutil.rmtree(temp_backup, ignore_errors=True)
            raise

    def _create_backup_metadata(self, backup_path: Path, backup_name: str) -> None:
        """Create metadata file for the backup"""
        metadata = {
            "backup_name": backup_name,
            "timestamp": datetime.now().isoformat(),
            "database_path": str(self.db_path),
            "backup_path": str(backup_path),
            "size_bytes": self._get_directory_size(backup_path),
            "checksum": self._calculate_checksum(backup_path)
        }

        metadata_path = backup_path.parent / f"{backup_name}.meta.json"
        with open(metadata_path, 'w') as f:
            json.dump(metadata, f, indent=2)

    def _get_directory_size(self, path: Path) -> int:
        """Calculate total size of a directory in bytes"""
        return sum(f.stat().st_size for f in path.rglob('*') if f.is_file())

    def _calculate_checksum(self, path: Path) -> str:
        """Calculate SHA256 checksum of the backup"""
        sha256_hash = hashlib.sha256()

        # Hash directory contents
        for root, _, files in os.walk(path):
            for file in sorted(files):
                file_path = Path(root) / file
                with open(file_path, 'rb') as f:
                    for byte_block in iter(lambda: f.read(4096), b""):
                        sha256_hash.update(byte_block)

        return sha256_hash.hexdigest()

    def upload_to_decentralized_archive(self, backup_path: str) -> bool:
        """
        Upload backup to decentralized archive layer
        Returns True if upload was successful
        """
        # Implementation would integrate with decentralized storage providers
        # For example: IPFS, Arweave, Filecoin, etc.

        logger.info(f"Uploading backup to decentralized archive: {backup_path}")

        # Placeholder for actual upload logic
        # This would be replaced with specific decentralized storage integration

        logger.info("Upload completed (placeholder - replace with actual integration)")
        return True

    def restore_from_backup(self, backup_path: str, target_path: Optional[str] = None) -> bool:
        """
        Restore database from backup
        Returns True if restore was successful
        """
        backup_path = Path(backup_path)

        if not backup_path.exists():
            raise FileNotFoundError(f"Backup not found: {backup_path}")

        if target_path:
            target_path = Path(target_path)
            if target_path.exists():
                shutil.rmtree(target_path)
            target_path.mkdir(parents=True)
        else:
            target_path = self.db_path

        logger.info(f"Restoring database from backup: {backup_path}")

        try:
            # Restore based on backup type
            if backup_path.suffix == '.rdb':
                # Redis RDB format
                shutil.copy(backup_path, target_path / "dump.rdb")
            else:
                # Directory backup
                shutil.copytree(backup_path, target_path)

            logger.info(f"Restore completed successfully to: {target_path}")
            return True

        except Exception as e:
            logger.error(f"Restore failed: {str(e)}")
            raise

    def verify_backup(self, backup_path: str) -> bool:
        """
        Verify a backup's integrity
        Returns True if backup is valid
        """
        backup_path = Path(backup_path)
        metadata_path = backup_path.parent / f"{backup_path.name}.meta.json"

        if not metadata_path.exists():
            logger.error("Backup metadata not found")
            return False

        # Load metadata
        with open(metadata_path, 'r') as f:
            metadata = json.load(f)

        # Verify checksum
        current_checksum = self._calculate_checksum(backup_path)
        if current_checksum != metadata.get('checksum'):
            logger.error("Backup checksum verification failed")
            return False

        logger.info("Backup verification successful")
        return True

def main():
    """Entry point for FalkorDB backup operations"""
    backup = FalkorDBBackup()

    # Example usage
    try:
        # Create backup
        backup_path = backup.create_backup()
        logger.info(f"Created backup at: {backup_path}")

        # Verify backup
        if backup.verify_backup(backup_path):
            logger.info("Backup verification passed")

            # Upload to decentralized archive
            if backup.upload_to_decentralized_archive(backup_path):
                logger.info("Backup uploaded to decentralized archive")
        else:
            logger.error("Backup verification failed")

    except Exception as e:
        logger.error(f"Backup operation failed: {str(e)}")
        sys.exit(1)

if __name__ == "__main__":
    main()
