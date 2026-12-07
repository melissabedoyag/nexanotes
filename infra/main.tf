# Infrastructure de NexaNotes sur AWS (extrait pédagogique, VOLONTAIREMENT mal configuré)
terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = "eu-west-3"
}

# Bucket des exports de notes
resource "aws_s3_bucket" "exports" {
  bucket = "nexanotes-exports-demo"
}

resource "aws_s3_bucket_acl" "exports" {
  bucket = aws_s3_bucket.exports.id
  acl    = "public-read"
}

# Groupe de sécurité de la machine d'administration
resource "aws_security_group" "admin" {
  name        = "nexanotes-admin"
  description = "Acces administration"

  ingress {
    description = "SSH"
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}
