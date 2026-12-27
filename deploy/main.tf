# One server and one private database. See README.md in this folder.
# The state file holds the database password. It is git-ignored: never commit it.

terraform {
  required_providers {
    aws    = { source = "hashicorp/aws", version = "~> 6.0" }
    random = { source = "hashicorp/random", version = "~> 3.0" }
  }
}

variable "region" { default = "ap-south-2" } # Hyderabad
variable "ssh_public_key" { type = string }
variable "admin_ip" {
  description = "The only address that may use SSH"
  type        = string
}

provider "aws" {
  region = var.region
  default_tags { tags = { Project = "ndr-rescue" } }
}

data "aws_vpc" "default" { default = true }

data "aws_ssm_parameter" "ubuntu" {
  name = "/aws/service/canonical/ubuntu/server/24.04/stable/current/arm64/hvm/ebs-gp3/ami-id"
}

resource "aws_security_group" "server" {
  name   = "ndr-rescue-server"
  vpc_id = data.aws_vpc.default.id

  dynamic "ingress" {
    for_each = [80, 443]
    content {
      from_port   = ingress.value
      to_port     = ingress.value
      protocol    = "tcp"
      cidr_blocks = ["0.0.0.0/0"]
    }
  }
  ingress {
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["${var.admin_ip}/32"]
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "database" {
  name   = "ndr-rescue-database"
  vpc_id = data.aws_vpc.default.id

  ingress {
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.server.id]
  }
}

resource "aws_key_pair" "admin" {
  key_name   = "ndr-rescue"
  public_key = var.ssh_public_key
}

resource "aws_instance" "server" {
  ami                    = data.aws_ssm_parameter.ubuntu.value
  instance_type          = "t4g.small" # ARM, like the Mac the images are built on
  key_name               = aws_key_pair.admin.key_name
  vpc_security_group_ids = [aws_security_group.server.id]
  user_data              = <<-EOF
    #!/bin/bash
    apt-get update
    apt-get install -y docker.io docker-compose-v2
    usermod -aG docker ubuntu
  EOF

  metadata_options { http_tokens = "required" }
  root_block_device {
    volume_size = 20
    volume_type = "gp3"
    encrypted   = true
  }
  lifecycle { ignore_changes = [ami] } # a newer image must not replace the running server
}

resource "aws_eip" "server" { instance = aws_instance.server.id }

resource "random_password" "database" {
  length  = 32
  special = false
}

resource "aws_db_instance" "database" {
  identifier                 = "ndr-rescue"
  engine                     = "postgres"
  engine_version             = "17"
  instance_class             = "db.t4g.micro"
  allocated_storage          = 20
  storage_type               = "gp3"
  storage_encrypted          = true
  db_name                    = "ndr_rescue"
  username                   = "ndr"
  password                   = random_password.database.result
  vpc_security_group_ids     = [aws_security_group.database.id]
  publicly_accessible        = false
  backup_retention_period    = 1
  auto_minor_version_upgrade = true
  skip_final_snapshot        = true # sandbox data. `terraform destroy` deletes it for good.
}

output "ip" { value = aws_eip.server.public_ip }
output "database_url" {
  value     = "postgresql+asyncpg://ndr:${random_password.database.result}@${aws_db_instance.database.endpoint}/ndr_rescue?ssl=require"
  sensitive = true
}
