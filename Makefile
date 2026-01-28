.PHONY: help install test build deploy validate destroy clean

ENVIRONMENT ?= dev
AWS_REGION ?= us-east-1
DEPLOYMENT_METHOD ?= cdk

help:
	@echo "E-Commerce Analytics Pipeline - Available Commands"
	@echo ""
	@echo "Setup & Installation:"
	@echo "  make install              - Install all dependencies"
	@echo "  make setup-cdk            - Setup AWS CDK environment"
	@echo "  make setup-tf             - Setup Terraform environment"
	@echo ""
	@echo "Development:"
	@echo "  make test                 - Run unit tests"
	@echo "  make lint                 - Run linting (pylint, flake8)"
	@echo "  make format               - Format code with black"
	@echo "  make generate-data        - Generate synthetic test data"
	@echo ""
	@echo "Deployment:"
	@echo "  make build                - Build Lambda packages"
	@echo "  make deploy               - Deploy to AWS (CDK default)"
	@echo "  make deploy-tf            - Deploy with Terraform"
	@echo "  make deploy-sam           - Deploy with SAM"
	@echo ""
	@echo "Testing:"
	@echo "  make validate             - Validate deployment"
	@echo "  make load-test            - Run load testing with K6"
	@echo "  make e2e-test             - Run end-to-end tests"
	@echo ""
	@echo "Monitoring:"
	@echo "  make logs                 - Tail Lambda logs"
	@echo "  make metrics              - Show CloudWatch metrics"
	@echo "  make dashboard            - Open CloudWatch dashboard"
	@echo ""
	@echo "Cleanup:"
	@echo "  make destroy              - Destroy AWS resources"
	@echo "  make clean                - Clean local build artifacts"
	@echo ""
	@echo "Environment variables:"
	@echo "  ENVIRONMENT               - dev, staging, prod (default: dev)"
	@echo "  AWS_REGION                - AWS region (default: us-east-1)"
	@echo "  DEPLOYMENT_METHOD         - cdk, terraform, sam (default: cdk)"

install:
	@echo "Installing dependencies..."
	pip install -r requirements.txt
	pip install -r infrastructure/cdk/requirements.txt
	pip install pytest pytest-cov pylint flake8 black
	@echo "✓ Dependencies installed"

setup-cdk:
	@echo "Setting up AWS CDK..."
	cd infrastructure/cdk && \
	python -m venv venv && \
	source venv/bin/activate && \
	pip install -r requirements.txt && \
	cdk bootstrap aws://$(shell aws sts get-caller-identity --query Account --output text)/$(AWS_REGION)
	@echo "✓ CDK setup complete"

setup-tf:
	@echo "Setting up Terraform..."
	cd infrastructure/terraform && \
	terraform init -backend-config="region=$(AWS_REGION)"
	@echo "✓ Terraform setup complete"

test:
	@echo "Running unit tests..."
	pytest tests/unit/ -v --cov=src --cov-report=html
	@echo "✓ Unit tests passed"

lint:
	@echo "Linting Python code..."
	pylint src/ || true
	flake8 src/ || true
	@echo "✓ Linting complete"

format:
	@echo "Formatting code with black..."
	black src/ tests/ --line-length=100
	@echo "✓ Code formatted"

build:
	@echo "Building Lambda packages..."
	mkdir -p dist/
	cd src && zip -r ../dist/lambda-layer.zip . -x "tests/*" "*.pyc"
	@echo "✓ Lambda packages built"

deploy:
	@echo "Deploying with $(DEPLOYMENT_METHOD)..."
	@if [ "$(DEPLOYMENT_METHOD)" = "cdk" ]; then \
		cd infrastructure/cdk && \
		source venv/bin/activate && \
		cdk deploy -c environment=$(ENVIRONMENT) --require-approval never; \
	elif [ "$(DEPLOYMENT_METHOD)" = "terraform" ]; then \
		cd infrastructure/terraform && \
		terraform apply -auto-approve -var="environment=$(ENVIRONMENT)"; \
	elif [ "$(DEPLOYMENT_METHOD)" = "sam" ]; then \
		sam deploy --guided; \
	fi
	@echo "✓ Deployment complete"

deploy-tf:
	@echo "Deploying with Terraform..."
	cd infrastructure/terraform && \
	terraform apply -auto-approve -var="environment=$(ENVIRONMENT)"
	@echo "✓ Terraform deployment complete"

deploy-sam:
	@echo "Deploying with AWS SAM..."
	sam build --use-container
	sam deploy --guided
	@echo "✓ SAM deployment complete"

validate:
	@echo "Validating deployment..."
	./scripts/deploy.sh validate
	@echo "✓ Validation complete"

destroy:
	@echo "Destroying AWS resources ($(ENVIRONMENT))..."
	@read -p "Are you sure? (yes/no): " confirm && \
	if [ "$$confirm" = "yes" ]; then \
		if [ "$(DEPLOYMENT_METHOD)" = "cdk" ]; then \
			cd infrastructure/cdk && \
			source venv/bin/activate && \
			cdk destroy -c environment=$(ENVIRONMENT) --force; \
		elif [ "$(DEPLOYMENT_METHOD)" = "terraform" ]; then \
			cd infrastructure/terraform && \
			terraform destroy -auto-approve -var="environment=$(ENVIRONMENT)"; \
		fi; \
		echo "✓ Resources destroyed"; \
	else \
		echo "Destroy cancelled"; \
	fi

clean:
	@echo "Cleaning up build artifacts..."
	rm -rf dist/ build/ *.egg-info/
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	rm -rf .pytest_cache/ .coverage htmlcov/
	@echo "✓ Cleanup complete"

generate-data:
	@echo "Generating test data..."
	python scripts/generate_test_data.py \
		--count 1000 \
		--anomalies 50 \
		--file event-samples/test_events.jsonl
	@echo "✓ Test data generated"

logs:
	@echo "Tailing Lambda logs for $(ENVIRONMENT)..."
	@aws logs tail /aws/lambda/ecommerce-api-handler-$(ENVIRONMENT) --follow

metrics:
	@echo "CloudWatch metrics for $(ENVIRONMENT):"
	@aws cloudwatch get-metric-statistics \
		--namespace AWS/Lambda \
		--metric-name Duration \
		--dimensions Name=FunctionName,Value=ecommerce-api-handler-$(ENVIRONMENT) \
		--start-time $$(date -u -d '1 hour ago' +%Y-%m-%dT%H:%M:%S) \
		--end-time $$(date -u +%Y-%m-%dT%H:%M:%S) \
		--period 300 \
		--statistics Average,Maximum

dashboard:
	@echo "Opening CloudWatch dashboard..."
	@DASHBOARD_NAME=$$(aws cloudwatch describe-dashboards \
		--query "DashboardEntries[?contains(DashboardName, 'ecommerce-analytics')].DashboardName" \
		--output text | head -1); \
	if [ -z "$$DASHBOARD_NAME" ]; then \
		echo "Dashboard not found"; \
	else \
		echo "https://console.aws.amazon.com/cloudwatch/home?region=$(AWS_REGION)#dashboards:name=$$DASHBOARD_NAME"; \
	fi

load-test:
	@echo "Running load test..."
	@if command -v k6 &> /dev/null; then \
		k6 run tests/load/k6_test.js; \
	else \
		echo "K6 not installed. Install from https://k6.io/docs/getting-started/installation/"; \
	fi

e2e-test:
	@echo "Running end-to-end tests..."
	pytest tests/integration/ -v
	@echo "✓ E2E tests passed"

.DEFAULT_GOAL := help
