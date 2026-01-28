#!/bin/bash
# Deployment script for AWS Serverless E-Commerce Analytics Pipeline
# Supports CDK, Terraform, and SAM deployment methods

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Configuration
ENVIRONMENT=${ENVIRONMENT:-dev}
DEPLOYMENT_METHOD=${DEPLOYMENT_METHOD:-cdk}  # cdk, terraform, or sam
AWS_REGION=${AWS_REGION:-us-east-1}
AWS_ACCOUNT=$(aws sts get-caller-identity --query Account --output text)

echo -e "${GREEN}E-Commerce Analytics Pipeline Deployment${NC}"
echo "Environment: $ENVIRONMENT"
echo "Deployment Method: $DEPLOYMENT_METHOD"
echo "AWS Region: $AWS_REGION"
echo "AWS Account: $AWS_ACCOUNT"
echo ""

# Function to log messages
log_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Function to deploy with CDK
deploy_with_cdk() {
    log_info "Deploying with AWS CDK..."
    
    cd infrastructure/cdk
    
    # Install dependencies
    if [ ! -d "venv" ]; then
        log_info "Creating Python virtual environment..."
        python3 -m venv venv
        source venv/bin/activate
        pip install -r requirements.txt
    else
        source venv/bin/activate
    fi
    
    # Synthesize
    log_info "Synthesizing CDK template..."
    cdk synth -c environment=$ENVIRONMENT
    
    # Deploy
    log_info "Deploying stack..."
    cdk deploy \
        -c environment=$ENVIRONMENT \
        --require-approval never \
        --method direct \
        ecommerce-analytics-pipeline
    
    cd ../..
    log_info "CDK deployment complete!"
}

# Function to deploy with Terraform
deploy_with_terraform() {
    log_info "Deploying with Terraform..."
    
    cd infrastructure/terraform
    
    # Initialize
    log_info "Initializing Terraform..."
    terraform init \
        -backend-config="bucket=terraform-state-$AWS_ACCOUNT-$ENVIRONMENT" \
        -backend-config="key=ecommerce-analytics.tfstate" \
        -backend-config="region=$AWS_REGION"
    
    # Plan
    log_info "Planning Terraform deployment..."
    terraform plan \
        -var="environment=$ENVIRONMENT" \
        -var="aws_region=$AWS_REGION" \
        -out=tfplan
    
    # Apply
    log_info "Applying Terraform changes..."
    terraform apply tfplan
    
    # Export outputs
    log_info "Exporting outputs..."
    terraform output -json > outputs.json
    
    cd ../..
    log_info "Terraform deployment complete!"
}

# Function to deploy with SAM
deploy_with_sam() {
    log_info "Deploying with AWS SAM..."
    
    # Build
    log_info "Building SAM application..."
    sam build --use-container
    
    # Deploy
    log_info "Deploying SAM application..."
    sam deploy \
        --guided \
        --environment=AWS_ACCOUNT=$AWS_ACCOUNT \
        --environment=AWS_REGION=$AWS_REGION \
        --environment=ENVIRONMENT=$ENVIRONMENT
    
    log_info "SAM deployment complete!"
}

# Function to validate deployment
validate_deployment() {
    log_info "Validating deployment..."
    
    # Check API Gateway
    STACK_NAME="ecommerce-analytics-pipeline"
    API_ENDPOINT=$(aws cloudformation describe-stacks \
        --stack-name $STACK_NAME \
        --query "Stacks[0].Outputs[?OutputKey=='ApiEndpoint'].OutputValue" \
        --output text 2>/dev/null || echo "")
    
    if [ -z "$API_ENDPOINT" ]; then
        log_warn "Could not retrieve API endpoint"
        return 1
    fi
    
    log_info "API Endpoint: $API_ENDPOINT"
    
    # Test endpoint
    log_info "Testing API endpoint..."
    TEST_RESPONSE=$(curl -s -w "\n%{http_code}" -X POST "$API_ENDPOINT/sales" \
        -H "Content-Type: application/json" \
        -d '{
            "transaction_id": "test-001",
            "customer_id": "cust-001",
            "amount": 99.99,
            "category": "electronics",
            "timestamp": "'$(date -u +%Y-%m-%dT%H:%M:%SZ)'"
        }')
    
    HTTP_CODE=$(echo "$TEST_RESPONSE" | tail -n1)
    RESPONSE=$(echo "$TEST_RESPONSE" | sed '$d')
    
    if [ "$HTTP_CODE" = "200" ]; then
        log_info "API test successful!"
        echo "Response: $RESPONSE"
        return 0
    else
        log_error "API test failed with HTTP $HTTP_CODE"
        echo "Response: $RESPONSE"
        return 1
    fi
}

# Function to cleanup resources
cleanup_resources() {
    log_warn "Cleaning up AWS resources..."
    
    if [ "$DEPLOYMENT_METHOD" = "cdk" ]; then
        cd infrastructure/cdk
        source venv/bin/activate
        log_info "Destroying CDK stack..."
        cdk destroy -c environment=$ENVIRONMENT --force
        cd ../..
    elif [ "$DEPLOYMENT_METHOD" = "terraform" ]; then
        cd infrastructure/terraform
        log_info "Destroying Terraform resources..."
        terraform destroy \
            -var="environment=$ENVIRONMENT" \
            -var="aws_region=$AWS_REGION" \
            -auto-approve
        cd ../..
    fi
    
    log_info "Cleanup complete!"
}

# Main deployment logic
main() {
    case "$1" in
        deploy)
            case "$DEPLOYMENT_METHOD" in
                cdk)
                    deploy_with_cdk
                    ;;
                terraform)
                    deploy_with_terraform
                    ;;
                sam)
                    deploy_with_sam
                    ;;
                *)
                    log_error "Unknown deployment method: $DEPLOYMENT_METHOD"
                    exit 1
                    ;;
            esac
            
            validate_deployment
            ;;
        validate)
            validate_deployment
            ;;
        destroy)
            read -p "Are you sure you want to destroy resources? (yes/no): " confirm
            if [ "$confirm" = "yes" ]; then
                cleanup_resources
            else
                log_info "Cleanup cancelled"
            fi
            ;;
        *)
            echo "Usage: $0 {deploy|validate|destroy}"
            echo "Environment variables:"
            echo "  ENVIRONMENT       - dev, staging, prod (default: dev)"
            echo "  DEPLOYMENT_METHOD - cdk, terraform, sam (default: cdk)"
            echo "  AWS_REGION        - AWS region (default: us-east-1)"
            exit 1
            ;;
    esac
}

main "$@"
