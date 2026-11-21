# Automated Tool Manager for eSim

**A Python-based desktop application for managing eSim dependencies, detecting tools, checking compatibility, and generating reports.**

## 1. Project Overview

The Automated Tool Manager for eSim is a Python-based desktop application developed to simplify the management of external tools and dependencies required by eSim.

Managing multiple dependencies manually can be time-consuming. This application provides a centralized graphical interface to detect installed tools, identify missing dependencies, prepare installation instructions, check updates, verify compatibility, manage configurations, and generate reports.

The application supports Linux package-management workflows and provides platform-specific guidance for Windows users.

## 2. Key Features

### Tool Detection
- Automatically detects installed development tools.
- Identifies missing dependencies.
- Displays installed versions and tool status.

### Installation Management
- Identifies missing tools.
- Prepares installation commands and instructions.
- Supports dry-run previews.
- Provides Windows installation guidance.

### Update Management
- Checks for available updates on supported Linux environments.
- Identifies installed tools.
- Provides Windows update instructions.
- Supports dry-run previews.

### Compatibility Checking
- Compares installed versions against minimum and recommended versions.
- Identifies incompatible or missing tools.
- Displays compatibility warnings and recommendations.

### Configuration Management
- Manages operating-system and package-manager preferences.
- Configures installation and update timeouts.
- Controls confirmation settings and dry-run defaults.
- Supports saving application settings.

### Graphical Dashboard
- Provides a user-friendly Tkinter interface.
- Organizes functionality into eight sections.
- Displays tool status and system information.

### Logging and Reporting
- Maintains application activity logs.
- Generates reports in TXT, JSON, and CSV formats.
- Stores generated reports locally.

## 3. Technologies Used

| Technology | Purpose |
|---|---|
| Python | Main programming language |
| Tkinter | Graphical user interface |
| JSON | Configuration and structured data |
| CSV | Report generation |
| Logging | Application activity tracking |
| unittest | Automated testing |
| PowerShell | Windows development and testing |

## 4. Project Structure

```text
Automated_Tool_Manager_eSim/
│
├── main.py
├── README.md
├── requirements.txt
├── run_full_check.py
│
├── assets/
│
├── config/
│   ├── settings.json
│   └── tool_compatibility.json
│
├── gui/
│   ├── __init__.py
│   ├── app.py
│   ├── components.py
│   └── dashboard.py
│
├── modules/
│   ├── __init__.py
│   ├── tool_detector.py
│   ├── installer.py
│   ├── updater.py
│   ├── compatibility.py
│   ├── configuration.py
│   ├── logger.py
│   └── report_generator.py
│
├── tests/
│   ├── __init__.py
│   ├── test_compatibility.py
│   ├── test_configuration.py
│   ├── test_detector.py
│   ├── test_gui.py
│   ├── test_installer.py
│   ├── test_integration.py
│   ├── test_logger.py
│   ├── test_report_generator.py
│   └── test_updater.py
│
├── logs/
└── reports/
```

## 5. Core Modules

| Module | Responsibility |
|---|---|
| `tool_detector.py` | Detects installed tools and versions |
| `installer.py` | Handles installation planning and execution |
| `updater.py` | Manages software update operations |
| `compatibility.py` | Checks tool-version compatibility |
| `configuration.py` | Manages application settings |
| `logger.py` | Maintains application logs |
| `report_generator.py` | Generates TXT, JSON and CSV reports |
| `dashboard.py` | Implements the main graphical interface |
| `components.py` | Provides reusable GUI components |
| `app.py` | Initializes the graphical application |

## 6. Supported Tools

The application manages the following tools:

1. Python
2. Git
3. GCC
4. Ngspice
5. KiCad
6. Verilator
7. Xschem
8. GNU Make

## 7. Requirements

- Python 3.10 or later.
- Tkinter support.
- Linux package manager (APT or DNF) for supported automatic installation and update operations.

Python 3.14.0 was used successfully during development and testing.

No third-party Python packages are currently required by the application.

On Ubuntu/Debian, install Tkinter if necessary:

```bash
sudo apt install python3-tk
```

## 8. Installation and Setup

Clone or download the project.

Navigate to the project directory:

```bash
cd Automated_Tool_Manager_eSim
```

Install dependencies:

```bash
pip install -r requirements.txt
```

## 9. Running the Application

Start the application:

```bash
python main.py
```

The graphical dashboard will open.

The application provides eight main sections:

- Dashboard
- Detect Tools
- Install Tools
- Update Tools
- Compatibility
- Configuration
- Logs
- About

## 10. Running Automated Tests

Run the complete unit test suite:

```bash
python -m unittest discover -s tests -v
```

### Full Project Health Check

The project also includes an automated health-check script:

```bash
python run_full_check.py
```

This script checks:

- Python code compilation.
- Automated unit tests.
- Module imports.
- GUI startup.
- GUI section creation.
- GUI navigation.

### Verified Test Results

| Test Category | Result |
|---|---:|
| Automated unit tests | 545 passed |
| Python compilation | Passed |
| Module imports | 11/11 passed |
| GUI startup | Passed |
| GUI sections | 8/8 created |
| GUI navigation | Passed |
| Total health checks | 16/16 passed |

**Overall Result: ALL CHECKS PASSED**

These results represent the development environment tested during project development.

## 11. Platform Support

| Feature | Linux | Windows |
|---|---|---|
| Tool Detection | Supported | Supported |
| Installation Guidance | Supported | Supported |
| Automatic Installation | Package-manager dependent | Disabled |
| Update Checking | Supported package-manager workflows | Limited |
| Compatibility Checking | Supported | Supported |
| Report Generation | Supported | Supported |
| Configuration Management | Supported | Supported |

**Windows Compatibility Notice:**

eSim is primarily developed and tested for Linux environments. Some dependencies have limited native Windows support.

Windows users are provided with installation and update guidance. WSL2 or MSYS2 can be used to access additional development tools.

## 12. Safety Considerations

- Installation and update operations use explicit confirmation settings.
- Dry-run mode allows users to preview operations.
- Unsupported Windows installation and update commands are not executed automatically.
- Compatibility checks use configurable version requirements.
- Application activities are recorded in log files.

## 13. Future Improvements

- Improved Windows package-manager integration.
- More comprehensive update detection.
- Additional operating-system support.
- Persistent installation and update history.
- Expanded compatibility rules.
- Enhanced dashboard functionality.
- Improved dependency management.

## 14. Author

**Shaumik Ghosh**

## 15. Project Information

**Project Name:** Automated Tool Manager for eSim  
**Version:** 1.0.0  
**Programming Language:** Python  
**GUI Framework:** Tkinter  
**Project Domain:** Software and Dependency Management  

Developed as a project related to eSim dependency management.