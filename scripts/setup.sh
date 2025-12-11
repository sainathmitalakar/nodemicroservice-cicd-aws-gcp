#!/bin/bash

# Multi-Cloud Microservices Setup Script
# This script automates the initial setup and validation of the deployment environment

set -euo pipefail

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
REQUIRED_PYTHON_VERSION="3.9"
REQUIRED_PULUMI_VERSION="3.100.0"
REQUIRED_AWS_CLI_VERSION="2.0"
PROJECT_NAME="microservices-multicloud"
DEFAULT_AWS_REGION="us-west-2"
DEFAULT_GCP_REGION="us-central1"

# Functions
log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

check_command() {
    if command -v "$1" &> /dev/null; then
        log_success "$1 is installed"
        return 0
    else
        log_error "$1 is not installed"
        return 1
    fi
}

version_gt() {
    test "$(printf '%s\n' "$@" | sort -V | head -n 1)" != "$1"
}

check_version() {
    local cmd=$1
    local required_version=$2
    local current_version

    case $cmd in
        "python")
            current_version=$(python --version 2>&1 | cut -d' ' -f2)
            ;;
        "pulumi")
            current_version=$(pulumi version | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -n1)
            ;;
        "aws")
            current_version=$(aws --version | cut -d'/' -f2 | cut -d' ' -f1)
            ;;
        *)
            log_error "Unknown command for version check: $cmd"
            return 1
            ;;
    esac

    if version_gt "$current_version" "$required_version" || [ "$current_version" == "$required_version" ]; then
        log_success "$cmd version $current_version meets requirement (>= $required_version)"
        return 0
    else
        log_error "$cmd version $current_version does not meet requirement (>= $required_version)"
        return 1
    fi
}

check_prerequisites() {
    log_info "Checking prerequisites..."

    local all_good=true

    # Check required commands
    if ! check_command "python"; then
        log_error "Please install Python >= $REQUIRED_PYTHON_VERSION"
        all_good=false
    else
        if ! check_version "python" "$REQUIRED_PYTHON_VERSION"; then
            all_good=false
        fi
    fi

    if ! check_command "pip"; then
        log_error "Please install pip"
        all_good=false
    fi

    if ! check_command "pulumi"; then
        log_error "Please install Pulumi CLI >= $REQUIRED_PULUMI_VERSION"
        log_info "Installation instructions: https://www.pulumi.com/docs/get-started/install/"
        all_good=false
    else
        if ! check_version "pulumi" "$REQUIRED_PULUMI_VERSION"; then
            all_good=false
        fi
    fi

    if ! check_command "aws"; then
        log_error "Please install AWS CLI >= $REQUIRED_AWS_CLI_VERSION"
        log_info "Installation instructions: https://aws.amazon.com/cli/"
        all_good=false
    else
        if ! check_version "aws" "$REQUIRED_AWS_CLI_VERSION"; then
            all_good=false
        fi
    fi

    if ! check_command "gcloud"; then
        log_error "Please install Google Cloud CLI"
        log_info "Installation instructions: https://cloud.google.com/sdk/docs/install"
        all_good=false
    fi

    if ! check_command "docker"; then
        log_warning "Docker is not installed. It's required for building microservices."
        log_info "Installation instructions: https://docs.docker.com/get-docker/"
    fi

    if ! check_command "node"; then
        log_warning "Node.js is not installed. It's required for microservices development."
        log_info "Installation instructions: https://nodejs.org/"
    fi

    if [ "$all_good" = false ]; then
        log_error "Prerequisites check failed. Please install missing tools."
        exit 1
    fi

    log_success "All prerequisites are satisfied"
}

check_credentials() {
    log_info "Checking cloud credentials..."

    # Check AWS credentials
    if aws sts get-caller-identity &> /dev/null; then
        local aws_account=$(aws sts get-caller-identity --query Account --output text)
        local aws_user=$(aws sts get-caller-identity --query Arn --output text)
        log_success "AWS credentials configured for account: $aws_account"
        log_info "AWS user: $aws_user"
    else
        log_error "AWS credentials are not configured"
        log_info "Run 'aws configure' or set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY"
        return 1
    fi

    # Check GCP credentials
    if gcloud auth list --filter=status:ACTIVE --format="value(account)" | head -1 &> /dev/null; then
        local gcp_account=$(gcloud auth list --filter=status:ACTIVE --format="value(account)" | head -1)
        log_success "GCP credentials configured for account: $gcp_account"

        local gcp_project=$(gcloud config get-value project 2>/dev/null || echo "not set")
        if [ "$gcp_project" != "not set" ]; then
            log_info "Default GCP project: $gcp_project"
        else
            log_warning "Default GCP project is not set. You'll need to specify it during configuration."
        fi
    else
        log_error "GCP credentials are not configured"
        log_info "Run 'gcloud auth login' to authenticate"
        return 1
    fi

    # Check Pulumi access token
    if [ -z "${PULUMI_ACCESS_TOKEN:-}" ]; then
        log_warning "PULUMI_ACCESS_TOKEN environment variable is not set"
        log_info "You can get a token from https://app.pulumi.com/settings/tokens"
        log_info "Set it with: export PULUMI_ACCESS_TOKEN=your_token"
    else
        log_success "Pulumi access token is configured"
    fi
}

setup_python_environment() {
    log_info "Setting up Python virtual environment..."

    if [ ! -d "venv" ]; then
        log_info "Creating virtual environment..."
        python -m venv venv
    else
        log_info "Virtual environment already exists"
    fi

    log_info "Activating virtual environment..."
    source venv/bin/activate

    log_info "Upgrading pip..."
    pip install --upgrade pip

    log_info "Installing Python dependencies..."
    pip install -r requirements.txt

    log_success "Python environment setup complete"
}

enable_gcp_apis() {
    log_info "Enabling required GCP APIs..."

    local project_id
    project_id=$(gcloud config get-value project 2>/dev/null || echo "")

    if [ -z "$project_id" ]; then
        log_error "No GCP project is set. Please run 'gcloud config set project PROJECT_ID'"
        return 1
    fi

    local apis=(
        "compute.googleapis.com"
        "container.googleapis.com"
        "run.googleapis.com"
        "cloudkms.googleapis.com"
        "monitoring.googleapis.com"
        "logging.googleapis.com"
        "cloudasset.googleapis.com"
        "cloudresourcemanager.googleapis.com"
        "iam.googleapis.com"
        "secretmanager.googleapis.com"
        "vpcaccess.googleapis.com"
        "cloudbuild.googleapis.com"
    )

    for api in "${apis[@]}"; do
        log_info "Enabling $api..."
        if gcloud services enable "$api" --project="$project_id"; then
            log_success "Enabled $api"
        else
            log_error "Failed to enable $api"
        fi
    done

    log_success "GCP APIs enabled"
}

create_pulumi_stacks() {
    log_info "Creating Pulumi stacks..."

    # Get GCP project for dev environment
    local gcp_project_dev
    read -p "Enter GCP project ID for development environment: " gcp_project_dev

    # Create development stack
    if pulumi stack ls | grep -q "dev"; then
        log_info "Development stack already exists"
    else
        log_info "Creating development stack..."
        pulumi stack init dev
    fi

    log_info "Configuring development stack..."
    pulumi stack select dev
    pulumi config set aws:region "$DEFAULT_AWS_REGION"
    pulumi config set gcp:project "$gcp_project_dev"
    pulumi config set gcp:region "$DEFAULT_GCP_REGION"
    pulumi config set environment dev
    pulumi config set "$PROJECT_NAME:projectName" "$PROJECT_NAME"

    log_success "Development stack configured"

    # Ask if user wants to create staging and production stacks
    read -p "Create staging stack? (y/N): " create_staging
    if [[ $create_staging =~ ^[Yy]$ ]]; then
        local gcp_project_staging
        read -p "Enter GCP project ID for staging environment: " gcp_project_staging

        if pulumi stack ls | grep -q "staging"; then
            log_info "Staging stack already exists"
        else
            log_info "Creating staging stack..."
            pulumi stack init staging
        fi

        log_info "Configuring staging stack..."
        pulumi stack select staging
        pulumi config set aws:region "$DEFAULT_AWS_REGION"
        pulumi config set gcp:project "$gcp_project_staging"
        pulumi config set gcp:region "$DEFAULT_GCP_REGION"
        pulumi config set environment staging
        pulumi config set "$PROJECT_NAME:projectName" "$PROJECT_NAME"

        log_success "Staging stack configured"
    fi

    read -p "Create production stack? (y/N): " create_prod
    if [[ $create_prod =~ ^[Yy]$ ]]; then
        local gcp_project_prod
        read -p "Enter GCP project ID for production environment: " gcp_project_prod

        if pulumi stack ls | grep -q "prod"; then
            log_info "Production stack already exists"
        else
            log_info "Creating production stack..."
            pulumi stack init prod
        fi

        log_info "Configuring production stack..."
        pulumi stack select prod
        pulumi config set aws:region "$DEFAULT_AWS_REGION"
        pulumi config set gcp:project "$gcp_project_prod"
        pulumi config set gcp:region "$DEFAULT_GCP_REGION"
        pulumi config set environment prod
        pulumi config set "$PROJECT_NAME:projectName" "$PROJECT_NAME"

        log_success "Production stack configured"
    fi

    # Switch back to dev stack
    pulumi stack select dev
}

validate_configuration() {
    log_info "Validating Pulumi configuration..."

    # Run a preview to validate the configuration
    if pulumi preview --non-interactive; then
        log_success "Configuration validation passed"
    else
        log_error "Configuration validation failed"
        log_info "Please check your configuration and try again"
        return 1
    fi
}

setup_git_hooks() {
    log_info "Setting up Git hooks..."

    if [ -d ".git" ]; then
        # Create pre-commit hook for security checks
        cat > .git/hooks/pre-commit << 'EOF'
#!/bin/bash

# Run security checks before commit
echo "Running security checks..."

# Check for secrets
if command -v gitleaks &> /dev/null; then
    gitleaks detect --verbose --no-git
fi

# Run Python linting
if [ -f "requirements.txt" ]; then
    source venv/bin/activate 2>/dev/null || true
    if command -v flake8 &> /dev/null; then
        flake8 --max-line-length=120 --ignore=E203,W503 .
    fi
fi

echo "Security checks completed"
EOF

        chmod +x .git/hooks/pre-commit
        log_success "Git hooks configured"
    else
        log_warning "Not in a Git repository. Git hooks not configured."
    fi
}

print_next_steps() {
    log_success "Setup completed successfully!"
    echo
    log_info "Next steps:"
    echo "1. Review the configuration in config/settings.py"
    echo "2. Customize the infrastructure for your needs"
    echo "3. Deploy to development:"
    echo "   pulumi stack select dev"
    echo "   pulumi up"
    echo "4. Review the deployment guide: docs/DEPLOYMENT.md"
    echo "5. Set up CI/CD pipelines (see ci-cd/ directory)"
    echo
    log_info "Useful commands:"
    echo "  pulumi stack ls                 # List all stacks"
    echo "  pulumi config                   # View current configuration"
    echo "  pulumi preview                  # Preview changes"
    echo "  pulumi up                       # Deploy infrastructure"
    echo "  pulumi stack output             # View stack outputs"
    echo
    log_info "For more information, see docs/README.md"
}

main() {
    echo "=========================================="
    echo "Multi-Cloud Microservices Setup"
    echo "=========================================="
    echo

    check_prerequisites
    check_credentials
    setup_python_environment

    # Ask about GCP APIs
    read -p "Enable required GCP APIs? (recommended) (Y/n): " enable_apis
    if [[ ! $enable_apis =~ ^[Nn]$ ]]; then
        enable_gcp_apis
    fi

    create_pulumi_stacks
    validate_configuration
    setup_git_hooks
    print_next_steps
}

# Check if script is being sourced or executed
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi