output "app_url" {
  value = "${local.https ? "https" : "http"}://${aws_lb.main.dns_name}"
}

output "ecr_repositories" {
  value = { for k, r in aws_ecr_repository.app : k => r.repository_url }
}

output "ecs_cluster" {
  value = aws_ecs_cluster.main.name
}

output "github_deploy_role_arn" {
  description = "Set as the AWS_DEPLOY_ROLE_ARN variable of the matching GitHub environment"
  value       = aws_iam_role.github_deploy.arn
}

output "secrets_to_populate" {
  description = "Set these values manually (aws secretsmanager put-secret-value); Terraform never stores them"
  value       = { for k, s in aws_secretsmanager_secret.app : k => s.name }
}

output "mlflow_internal_uri" {
  value = local.mlflow_uri
}

output "mlflow_artifact_bucket" {
  value = aws_s3_bucket.mlflow_artifacts.bucket
}

output "jobs_task_definition" {
  value = aws_ecs_task_definition.jobs.family
}

output "network" {
  value = { subnets = aws_subnet.public[*].id, api_security_group = aws_security_group.api.id }
}
