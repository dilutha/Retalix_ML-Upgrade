resource "aws_ecs_cluster" "main" {
  name = local.name
  setting {
    name  = "containerInsights"
    value = var.environment == "production" ? "enabled" : "disabled"
  }
}

resource "aws_ecs_cluster_capacity_providers" "main" {
  cluster_name       = aws_ecs_cluster.main.name
  capacity_providers = ["FARGATE", "FARGATE_SPOT"]
  default_capacity_provider_strategy {
    capacity_provider = "FARGATE"
    weight            = 1
  }
}

# Private DNS so the API and jobs reach MLflow at http://mlflow.<namespace>:5000 without a public endpoint.
resource "aws_service_discovery_private_dns_namespace" "main" {
  name = "${local.name}.internal"
  vpc  = aws_vpc.main.id
}

resource "aws_service_discovery_service" "mlflow" {
  name = "mlflow"
  dns_config {
    namespace_id = aws_service_discovery_private_dns_namespace.main.id
    dns_records {
      type = "A"
      ttl  = 10
    }
    routing_policy = "MULTIVALUE"
  }
}

resource "aws_cloudwatch_log_group" "app" {
  for_each          = toset(["api", "web", "mlflow", "jobs"])
  name              = "/ecs/${local.name}/${each.key}"
  retention_in_days = var.log_retention_days
}

locals {
  image      = { for k, r in aws_ecr_repository.app : k => "${r.repository_url}:${var.image_tag}" }
  mlflow_uri = "http://mlflow.${aws_service_discovery_private_dns_namespace.main.name}:5000"
  log_config = { for k, g in aws_cloudwatch_log_group.app : k => {
    logDriver = "awslogs"
    options = {
      awslogs-group         = g.name
      awslogs-region        = var.aws_region
      awslogs-stream-prefix = k
    }
  } }
  api_environment = [
    { name = "ENVIRONMENT", value = var.environment },
    { name = "LOG_JSON", value = "true" },
    { name = "SUPABASE_URL", value = var.supabase_url },
    { name = "SUPABASE_JWT_ISSUER", value = var.supabase_jwt_issuer },
    # Serve the model baked into the image (parity-tested). Switch to "mlflow" + MODEL_URI to serve the
    # registry's @production alias; see docs/MODEL_LIFECYCLE.md.
    { name = "MODEL_SOURCE", value = "local" },
    { name = "MODEL_URI", value = "models:/retalix-discontinuation-h13@production" },
    { name = "MLFLOW_TRACKING_URI", value = local.mlflow_uri },
  ]
  db_secret = [{ name = "DATABASE_URL", valueFrom = aws_secretsmanager_secret.app["database_url"].arn }]
}

resource "aws_ecs_task_definition" "api" {
  family                   = "${local.name}-api"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.api_cpu
  memory                   = var.api_memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.api_task.arn
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }
  container_definitions = jsonencode([{
    name                   = "api"
    image                  = local.image["api"]
    essential              = true
    portMappings           = [{ containerPort = 8000, protocol = "tcp" }]
    environment            = local.api_environment
    secrets                = local.db_secret
    readonlyRootFilesystem = false
    logConfiguration       = local.log_config["api"]
    healthCheck = {
      command     = ["CMD-SHELL", "curl -fsS http://127.0.0.1:8000/health || exit 1"]
      interval    = 30
      timeout     = 5
      retries     = 3
      startPeriod = 60
    }
  }])
}

# Jobs (ingest, batch_score, monitor, registry, users) use the API image with a different command.
# Only this task definition receives the service-role key.
resource "aws_ecs_task_definition" "jobs" {
  family                   = "${local.name}-jobs"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.api_cpu
  memory                   = var.api_memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.api_task.arn
  container_definitions = jsonencode([{
    name        = "jobs"
    image       = local.image["api"]
    essential   = true
    command     = ["python", "-m", "retalix_api.jobs.monitor"]
    environment = concat(local.api_environment, [{ name = "LOAD_MODEL_ON_STARTUP", value = "false" }])
    secrets = concat(local.db_secret, [{
      name      = "SUPABASE_SERVICE_ROLE_KEY"
      valueFrom = aws_secretsmanager_secret.app["supabase_service_role_key"].arn
    }])
    logConfiguration = local.log_config["jobs"]
  }])
}

resource "aws_ecs_task_definition" "web" {
  family                   = "${local.name}-web"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.web_cpu
  memory                   = var.web_memory
  execution_role_arn       = aws_iam_role.execution.arn
  container_definitions = jsonencode([{
    name         = "web"
    image        = local.image["web"]
    essential    = true
    portMappings = [{ containerPort = 3000, protocol = "tcp" }]
    # NEXT_PUBLIC_* values are compiled in at image build time (per environment, by deploy.yml).
    environment      = [{ name = "SUPABASE_URL_INTERNAL", value = var.supabase_url }]
    logConfiguration = local.log_config["web"]
  }])
}

resource "aws_ecs_task_definition" "mlflow" {
  family                   = "${local.name}-mlflow"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.mlflow_cpu
  memory                   = var.mlflow_memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.mlflow_task.arn
  container_definitions = jsonencode([{
    name         = "mlflow"
    image        = local.image["mlflow"]
    essential    = true
    portMappings = [{ containerPort = 5000, protocol = "tcp" }]
    environment = [
      { name = "MLFLOW_DB_HOST", value = aws_db_instance.mlflow.address },
      { name = "MLFLOW_DB_NAME", value = "mlflow" },
      { name = "MLFLOW_DB_SSLMODE", value = "require" },
      { name = "MLFLOW_ARTIFACTS_DESTINATION", value = "s3://${aws_s3_bucket.mlflow_artifacts.bucket}/artifacts" },
      { name = "MLFLOW_ALLOWED_HOSTS", value = "mlflow.${aws_service_discovery_private_dns_namespace.main.name},mlflow.${aws_service_discovery_private_dns_namespace.main.name}:5000,localhost,127.0.0.1,127.0.0.1:5000" },
    ]
    # RDS-managed secret JSON: {"username": ..., "password": ...}
    secrets = [
      { name = "MLFLOW_DB_USER", valueFrom = "${aws_db_instance.mlflow.master_user_secret[0].secret_arn}:username::" },
      { name = "MLFLOW_DB_PASSWORD", valueFrom = "${aws_db_instance.mlflow.master_user_secret[0].secret_arn}:password::" },
    ]
    logConfiguration = local.log_config["mlflow"]
  }])
}

# --- Services ---------------------------------------------------------------------------------------
# CI registers new task-definition revisions on deploy, so Terraform ignores the revision after creation.
resource "aws_ecs_service" "api" {
  name                              = "api"
  cluster                           = aws_ecs_cluster.main.id
  task_definition                   = aws_ecs_task_definition.api.arn
  desired_count                     = var.api_desired_count
  launch_type                       = "FARGATE"
  health_check_grace_period_seconds = 120
  enable_execute_command            = false
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  network_configuration {
    subnets          = aws_subnet.public[*].id
    security_groups  = [aws_security_group.api.id]
    assign_public_ip = true
  }
  load_balancer {
    target_group_arn = aws_lb_target_group.api.arn
    container_name   = "api"
    container_port   = 8000
  }
  lifecycle { ignore_changes = [task_definition] }
  depends_on = [aws_lb_listener_rule.api]
}

resource "aws_ecs_service" "web" {
  name            = "web"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.web.arn
  desired_count   = var.web_desired_count
  launch_type     = "FARGATE"
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  network_configuration {
    subnets          = aws_subnet.public[*].id
    security_groups  = [aws_security_group.web.id]
    assign_public_ip = true
  }
  load_balancer {
    target_group_arn = aws_lb_target_group.web.arn
    container_name   = "web"
    container_port   = 3000
  }
  lifecycle { ignore_changes = [task_definition] }
  depends_on = [aws_lb_listener.http]
}

resource "aws_ecs_service" "mlflow" {
  name            = "mlflow"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.mlflow.arn
  desired_count   = 1
  launch_type     = "FARGATE"
  network_configuration {
    subnets          = aws_subnet.public[*].id
    security_groups  = [aws_security_group.mlflow.id]
    assign_public_ip = true
  }
  service_registries { registry_arn = aws_service_discovery_service.mlflow.arn }
  lifecycle { ignore_changes = [task_definition] }
}

# --- Optional scheduled monitoring job (EventBridge Scheduler -> ECS RunTask) -------------------------
resource "aws_scheduler_schedule" "monitoring" {
  count               = var.enable_scheduled_monitoring ? 1 : 0
  name                = "${local.name}-monitoring"
  schedule_expression = var.monitoring_schedule
  flexible_time_window { mode = "OFF" }
  target {
    arn      = aws_ecs_cluster.main.arn
    role_arn = aws_iam_role.scheduler[0].arn
    ecs_parameters {
      task_definition_arn = aws_ecs_task_definition.jobs.arn_without_revision
      launch_type         = "FARGATE"
      network_configuration {
        subnets          = aws_subnet.public[*].id
        security_groups  = [aws_security_group.api.id]
        assign_public_ip = true
      }
    }
  }
}
