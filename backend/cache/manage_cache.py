#!/usr/bin/env python3
"""
Utility to manage initialization cache.

Usage:
    python backend/cache/manage_cache.py --status    # Check cache status
    python backend/cache/manage_cache.py --clear all  # Clear all caches
    python backend/cache/manage_cache.py --clear embeddings  # Clear just embeddings
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from cache_manager import CacheManager


def main():
    cache = CacheManager("chinook")
    
    if len(sys.argv) < 2:
        print_status(cache)
        return
    
    command = sys.argv[1]
    
    if command == "--status":
        print_status(cache)
    elif command == "--clear":
        what = sys.argv[2] if len(sys.argv) > 2 else "all"
        cache.clear(what)
        print(f"✓ Cleared {what} cache")
        print_status(cache)
    elif command == "--help":
        print_help()
    else:
        print(f"Unknown command: {command}")
        print_help()


def print_status(cache):
    """Print cache status."""
    print("\n" + "=" * 60)
    print("Cache Status")
    print("=" * 60)
    
    embeddings_exists = cache.embeddings_file.exists()
    values_exists = cache.value_index_file.exists()
    
    print(f"\nEmbeddings Cache: {embeddings_exists}")
    if embeddings_exists:
        size_mb = cache.embeddings_file.stat().st_size / 1024 / 1024
        print(f"  Path: {cache.embeddings_file}")
        print(f"  Size: {size_mb:.2f} MB")
    
    print(f"\nValue Index Cache: {values_exists}")
    if values_exists:
        size_mb = cache.value_index_file.stat().st_size / 1024 / 1024
        print(f"  Path: {cache.value_index_file}")
        print(f"  Size: {size_mb:.2f} MB")
    
    print(f"\nCache Location: {cache.cache_dir}")
    print("=" * 60 + "\n")


def print_help():
    print("""
Usage: python manage_cache.py [command]

Commands:
  --status              Show cache status
  --clear [what]        Clear cache (options: all, embeddings, values)
  --help                Show this help message

Examples:
  python manage_cache.py --status           # Check what's cached
  python manage_cache.py --clear all        # Clear everything
  python manage_cache.py --clear embeddings # Clear just embeddings
""")


if __name__ == "__main__":
    main()
