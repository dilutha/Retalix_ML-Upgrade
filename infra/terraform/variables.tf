variable "environment" {
  description = "staging or production"
  type        = string
  validation {
    condition     = contains(["staging", "production"], var.environment)
    error_message = "environment must be staging or production."
  }
}

variable "aws_region" {
  type    = string
  default = "eu-west-2"
}

variable "vpc_cidr" {
  type    = string
  default = "10.40.0.0/16"
}

variable "github_repository" {
  description = "owner/name of the GitHub repository allowed to deploy through OIDC"
  type        = string
}

variable "create_github_oidc_provider" {
  description = "Create the account-wide GitHub OIDC provider (set false if it already exists in the account)"
  type        = bool
  default     = true
}

variable "acm_certificate_arn" {
  description = "ACM certificate for the ALB HTTPS listener. Empty = HTTP only (acceptable for a private staging test, never for production)."
  type        = string
  default     = ""
}

variable "image_tag" {
  description = "Initial image tag for the task definitions. CI registers new revisions afterwards."
  type        = string
  default     = "bootstrap"
}

# --- Supabase (hosted project) -----------------------------------------------------------------------
variable "supabase_url" {
  description = "https://<project-ref>.supabase.co (public)"
  type        = string
}

variable "supabase_jwt_issuer" {
  description = "Usually <supabase_url>/auth/v1"
  type        = string
}

# --- Sizing (defaults are the smallest sensible values; see docs/DEPLOYMENT_GUIDE.md for the cost estimate) ---
variable "api_cpu" {
  type    = number
  default = 1024
}

variable "api_memory" {
  description = "The API loads the model, the processed history and the SHAP background in memory"
  type        = number
  default     = 3072
}

variable "web_cpu" {
  type    = number
  default = 256
}

variable "web_memory" {
  type    = number
  default = 512
}

variable "mlflow_cpu" {
  type    = number
  default = 512
}

variable "mlflow_memory" {
  type    = number
  default = 1024
}

variable "api_desired_count" {
  type    = number
  default = 1
}

variable "web_desired_count" {
  type    = number
  default = 1
}

variable "mlflow_db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "log_retention_days" {
  type    = number
  default = 30
}

variable "alarm_email" {
  description = "Optional e-mail for CloudWatch alarm notifications (subscription must be confirmed)"
  type        = string
  default     = ""
}

variable "enable_scheduled_monitoring" {
  description = "Run the monitoring job on a schedule (EventBridge Scheduler -> ECS task). Off until data and secrets are in place."
  type        = bool
  default     = false
}

variable "monitoring_schedule" {
  type    = string
  default = "cron(0 6 ? * MON *)"
}
