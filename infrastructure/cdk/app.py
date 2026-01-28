"""
AWS CDK app entry point for E-Commerce Analytics Pipeline.
Defines the main stack with all AWS resources.
"""

from aws_cdk import core
from ecommerce_stack import EcommerceAnalyticsStack


def main():
    """Create and configure CDK app."""
    app = core.App()
    
    # Read configuration from environment
    environment = app.node.try_get_context('environment') or 'dev'
    
    # Create main stack
    EcommerceAnalyticsStack(
        app,
        'ecommerce-analytics-pipeline',
        env=core.Environment(
            account=core.Token.as_string(core.Stack.of(app).account),
            region=core.Token.as_string(core.Stack.of(app).region)
        ),
        environment=environment,
        description='Serverless E-Commerce Analytics Pipeline on AWS'
    )
    
    app.synth()


if __name__ == '__main__':
    main()
