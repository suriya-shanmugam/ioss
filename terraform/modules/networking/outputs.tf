output "vpc_id" {
  description = "The ID of the main VPC created by this module."
  value       = aws_vpc.main.id
}

output "public_subnet_ids" {
  description = "List of IDs for the public subnets."
  value = [
    aws_subnet.public_az1.id,
    aws_subnet.public_az2.id,
  ]
}

output "private_subnet_ids" {
  description = "List of IDs for the private subnets." # (Empty list in current vpc.tf, but kept for future expansion)
  value       = []
}
