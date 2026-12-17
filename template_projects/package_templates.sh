#!/bin/bash

# Copyright (c) 2026 Westwood Robotics Team 1757
# PyKit Template Generation Script mimicking AdvantageKit template_projects setup

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

ROBOTPY_VERSION="2027.0.0a8.post1"
PROJECTS=(kitbot_2025 kitbot_2026 diff_drive skeleton)

mkdir -p generated
mkdir -p dist

for project in "${PROJECTS[@]}"; do
    rm -rf "generated/$project"
    rm -f "generated/$project.zip"
    rm -f "dist/$project.zip"

    echo "Packaging $project..."
    
    mkdir -p "generated/$project"
    
    # Copy project files ignoring build caches, virtual environments, and log outputs
    rsync -av --exclude='.venv' --exclude='__pycache__' --exclude='.pytest_cache' --exclude='.mypy_cache' --exclude='pyLogs' --exclude='logs' "$project/" "generated/$project/" > /dev/null

    # Create zip artifact
    cd "generated/$project"
    zip -r "../$project.zip" . > /dev/null
    cd "$SCRIPT_DIR"

    cp "generated/$project.zip" "dist/$project.zip"
    echo "Generated generated/$project.zip & dist/$project.zip"
done

echo "All PyKit template projects generated successfully."
