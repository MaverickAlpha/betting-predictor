#!/bin/bash

# Setup script for Betting Predictor on Kali Linux

echo "================================"
echo "Betting Predictor Setup"
echo "================================"
echo ""

# Check if Python 3 is installed
if ! command -v python3 &> /dev/null; then
    echo "❌ Python 3 not found. Installing..."
    sudo apt update
    sudo apt install -y python3 python3-pip
fi

# Check if pip is installed
if ! command -v pip3 &> /dev/null; then
    echo "❌ pip3 not found. Installing..."
    sudo apt install -y python3-pip
fi

echo "✅ Python 3 and pip3 are available"
echo ""

# Install dependencies
echo "Installing Python dependencies..."
pip3 install -r requirements.txt

if [ $? -eq 0 ]; then
    echo ""
    echo "================================"
    echo "✅ Setup Complete!"
    echo "================================"
    echo ""
    echo "To run the app:"
    echo "  python3 betting_predictor.py"
    echo ""
    echo "Quick start:"
    echo "  1. Run the app"
    echo "  2. Click 'Scrape All Betting Sites'"
    echo "  3. View predictions in the Current Races tab"
    echo ""
else
    echo ""
    echo "❌ Installation failed. Please check the errors above."
    exit 1
fi
