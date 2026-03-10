A **VPC (Virtual Private Cloud)** in Amazon Web Services is a **logically isolated virtual network** inside the AWS cloud where you can run your cloud resources (EC2 instances, databases, containers, etc.) in a controlled networking environment.

Think of it as **your own private data center network inside AWS**, where you decide:

* IP address ranges
* Subnets (public/private)
* Routing rules
* Internet access
* Security policies

---

# What a VPC Actually Is

A **VPC** is essentially a **custom virtual network** that you define within AWS.

Inside a VPC you can place resources like:

* Amazon EC2 instances (virtual servers)
* Amazon RDS databases
* Amazon Elastic Kubernetes Service clusters
* AWS Lambda functions connected to private networks

These resources can communicate with each other **securely inside the VPC**.

---

# Key Components of a VPC

### 1. Subnets

A **subnet** is a smaller network inside the VPC.

Example:

* **Public subnet** → accessible from the internet
* **Private subnet** → not accessible directly

Typical architecture:

```
VPC (10.0.0.0/16)
│
├── Public Subnet (10.0.1.0/24)
│     └── Web Servers
│
└── Private Subnet (10.0.2.0/24)
      └── Databases
```

---

### 2. Internet Gateway

An **Internet Gateway (IGW)** allows resources in a **public subnet** to communicate with the internet.

Without this, your servers **cannot reach the internet**.

---

### 3. Route Tables

Route tables control **where network traffic goes**.

Example rule:

| Destination | Target           |
| ----------- | ---------------- |
| 0.0.0.0/0   | Internet Gateway |

---

### 4. Security Groups

A **security group** acts like a **virtual firewall**.

Example rules:

* Allow HTTP (port 80)
* Allow HTTPS (port 443)
* Allow SSH (port 22)

---

### 5. Network ACLs

Another layer of security that controls traffic at the **subnet level**.

---

# Applications of VPC

## 1. Secure Web Applications

Typical 3-tier architecture:

```
Internet
   │
Load Balancer
   │
Public Subnet
   └── Web Servers
        │
Private Subnet
   └── Application Servers
        │
Private Subnet
   └── Database
```

Example services used:

* Amazon EC2 (servers)
* Elastic Load Balancing
* Amazon RDS

This design **protects the database from the internet**.

---

## 2. Hybrid Cloud Architecture

Companies connect their **on-premise data centers** to AWS using:

* AWS VPN
* AWS Direct Connect

This allows private communication between **corporate networks and AWS VPC**.

---

## 3. Microservices Architecture

Containers or services deployed using:

* Amazon Elastic Kubernetes Service
* Amazon ECS

These services communicate internally inside the VPC.

---

## 4. Isolated Environments

You can create separate VPCs for:

* Development
* Testing
* Production

This prevents environments from interfering with each other.

---

# Problems Solved by VPC

## 1. Network Isolation

Without VPC:

* All cloud resources might share networks.

With VPC:

* Your resources are **isolated from other AWS customers**.

---

## 2. Security Control

VPC allows **multiple security layers**:

* Security Groups
* Network ACLs
* Private Subnets

This reduces the risk of **data breaches**.

---

## 3. Controlled Internet Access

You can control which resources:

* Can access the internet
* Are accessible from the internet

Example:

* Web server → public
* Database → private

---

## 4. Custom Network Design

You can design networks like a real data center:

* Choose CIDR blocks
* Create subnets across multiple availability zones
* Configure routing

---

## 5. Compliance and Data Protection

Organizations handling **sensitive data** (finance, healthcare) can ensure:

* Private network communication
* Strict access control

---

# Simple Real-World Example

Imagine building an **e-commerce website**.

Inside your VPC:

```
VPC
│
├── Public Subnet
│   ├── Load Balancer
│   └── Web Servers
│
└── Private Subnet
    ├── Application Servers
    └── Database
```

Benefits:

* Customers reach web servers
* Application servers process orders
* Database remains private

---

# One-Line Summary

**AWS VPC = A private customizable network inside AWS where you securely run and connect your cloud resources.**

---

A **VPC (Virtual Private Cloud)** in Amazon Web Services is a customizable virtual network where you deploy AWS resources securely. To use a VPC effectively, you need to understand its **main components** and how they are **configured together**.

Below is a clear explanation with examples.

---

# 1. CIDR Block (IP Address Range)

### What it is

The **CIDR block** defines the **IP address range** of the VPC.

Example:

```
10.0.0.0/16
```

This means the VPC can contain **65,536 IP addresses**.

### Example

You create a VPC:

```
VPC: 10.0.0.0/16
```

Then divide it into subnets like:

| Subnet         | CIDR        |
| -------------- | ----------- |
| Public subnet  | 10.0.1.0/24 |
| Private subnet | 10.0.2.0/24 |

---

# 2. Subnets

### What it is

A **subnet** is a smaller network inside the VPC.

Subnets help organize resources and control access.

Two main types:

* **Public subnet** → can access the internet
* **Private subnet** → internal resources only

### Example Architecture

```
VPC (10.0.0.0/16)

Public Subnet (10.0.1.0/24)
   └── Web Server (EC2)

Private Subnet (10.0.2.0/24)
   └── Database
```

Web servers are accessible publicly, while databases remain private.

Resources often run on services like
Amazon EC2 instances.

---

# 3. Internet Gateway (IGW)

### What it is

An **Internet Gateway** allows communication between a VPC and the internet.

Without an IGW:

* instances cannot access the internet
* users cannot access public servers

### Example Configuration

1. Create VPC
2. Create Internet Gateway
3. Attach IGW to the VPC
4. Add route in route table

Example route:

| Destination | Target           |
| ----------- | ---------------- |
| 0.0.0.0/0   | Internet Gateway |

---

# 4. Route Tables

### What it is

Route tables control **where network traffic is directed**.

Each subnet must be associated with a route table.

### Example

Public subnet route table:

| Destination | Target           |
| ----------- | ---------------- |
| 10.0.0.0/16 | Local            |
| 0.0.0.0/0   | Internet Gateway |

Private subnet route table:

| Destination | Target |
| ----------- | ------ |
| 10.0.0.0/16 | Local  |

---

# 5. NAT Gateway

### What it is

A **NAT Gateway** allows instances in **private subnets to access the internet** without exposing them to incoming internet traffic.

### Example

Private servers may need to:

* download updates
* access APIs

But should **not be reachable from the internet**.

Setup:

```
Private Subnet → NAT Gateway → Internet Gateway → Internet
```

The NAT gateway is placed in a **public subnet**.

Example service:
AWS NAT Gateway

---

# 6. Security Groups

### What it is

A **Security Group** is a **virtual firewall for instances**.

It controls:

* inbound traffic
* outbound traffic

Example rules for a web server:

| Type  | Port | Source    |
| ----- | ---- | --------- |
| HTTP  | 80   | 0.0.0.0/0 |
| HTTPS | 443  | 0.0.0.0/0 |
| SSH   | 22   | Admin IP  |

Security groups are commonly attached to
Amazon EC2 instances.

---

# 7. Network ACL (Access Control List)

### What it is

A **Network ACL** is another firewall layer applied at the **subnet level**.

Difference:

| Feature | Security Group | NACL      |
| ------- | -------------- | --------- |
| Level   | Instance       | Subnet    |
| Type    | Stateful       | Stateless |

Example NACL rule:

| Rule               | Action |
| ------------------ | ------ |
| Allow HTTP         | Allow  |
| Deny suspicious IP | Deny   |

---

# 8. Elastic IP

### What it is

An **Elastic IP** is a **static public IP address** that you can assign to an instance.

Example:

* A web server needs a fixed IP for DNS.

You assign an Elastic IP to an
Amazon EC2 instance.

---

# 9. VPC Peering

### What it is

VPC Peering connects **two VPC networks** so they can communicate privately.

Example:

```
VPC A (Production)
     │
     │ VPC Peering
     │
VPC B (Analytics)
```

This allows resources in both VPCs to communicate securely.

---

# Example Complete VPC Configuration

A typical production architecture:

```
VPC (10.0.0.0/16)

           Internet
              │
      Internet Gateway
              │
       Public Subnet
       10.0.1.0/24
           │
     Load Balancer
           │
        Web Server
            │
      Private Subnet
      10.0.2.0/24
           │
     Application Server
           │
      Private Subnet
      10.0.3.0/24
           │
        Database
```

Resources may include:

* Amazon EC2 (web/app servers)
* Amazon RDS (database)
* Elastic Load Balancing (traffic distribution)

---

# Step-by-Step Basic VPC Setup

1. Create VPC (10.0.0.0/16)
2. Create public subnet (10.0.1.0/24)
3. Create private subnet (10.0.2.0/24)
4. Create Internet Gateway
5. Attach IGW to VPC
6. Create route tables
7. Associate public subnet with IGW route
8. Launch Amazon EC2 instances
9. Configure security groups

---

# Simple Summary

**Key VPC components:**

1. CIDR block – IP range
2. Subnets – network segments
3. Internet Gateway – internet access
4. Route Tables – traffic routing
5. NAT Gateway – internet for private instances
6. Security Groups – instance firewall
7. Network ACL – subnet firewall
8. Elastic IP – static public IP
9. VPC Peering – connect VPCs

---

# Example

Right now your Terraform creates an instance in Amazon EC2 inside a public subnet in Amazon Web Services, but **two important things are missing** for SSH access:

1. **A key pair**
2. **A security group allowing port 22**

Without these, you **cannot SSH into the instance**.

Below is the full process.

---

# 1. Ensure the Instance Has a Public IP

Your subnet already has:

```hcl
map_public_ip_on_launch = true
```

So instances launched there will receive a **public IP address**.

You can check it in the AWS console under the instance details.

---

# 2. Create an SSH Key Pair

SSH access requires a **key pair**.

Add this to Terraform:

```hcl
resource "aws_key_pair" "dev_key" {
  key_name   = "dev-key"
  public_key = file("~/.ssh/id_rsa.pub")
}
```

This uploads your **local public key** to AWS.

If you don’t have one, generate it:

```bash
ssh-keygen -t rsa -b 4096
```

This creates:

```
~/.ssh/id_rsa
~/.ssh/id_rsa.pub
```

---

# 3. Add a Security Group for SSH

Right now your instance has **no firewall rules** allowing SSH.

Create a security group:

```hcl
resource "aws_security_group" "ssh_sg" {
  name   = "allow_ssh"
  vpc_id = aws_vpc.main.id

  ingress {
    description = "SSH access"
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
```

This allows **SSH traffic on port 22**.

---

# 4. Attach Key and Security Group to Instance

Update your instance resource:

```hcl
resource "aws_instance" "web" {
  ami           = "ami-0b6c6ebed2801a5cb"
  instance_type = "t3.micro"
  subnet_id     = aws_subnet.public.id

  key_name               = aws_key_pair.dev_key.key_name
  vpc_security_group_ids = [aws_security_group.ssh_sg.id]

  tags = {
    Name = "Web-Server"
  }
}
```

---

# 5. Apply Terraform

Run:

```bash
terraform apply
```

Terraform will:

* create key pair
* create security group
* launch the instance

---

# 6. Get the Public IP

Find the public IP:

```bash
terraform state show aws_instance.web
```

or from the AWS console.

Example:

```
54.210.123.45
```

---

# 7. SSH Into the Instance

Since your AMI is **Ubuntu 22.04**, the default user is:

```
ubuntu
```

SSH command:

```bash
ssh -i ~/.ssh/id_rsa ubuntu@<PUBLIC_IP>
```

Example:

```bash
ssh -i ~/.ssh/id_rsa ubuntu@54.210.123.45
```

---

# 8. Verify It Works

You should see:

```
Welcome to Ubuntu 22.04 LTS
```

Now you are inside the server.

---

# Final Architecture

```
Internet
   │
Internet Gateway
   │
Public Subnet
   │
EC2 Instance
   │
Security Group (port 22 open)
```

Your instance in Amazon EC2 is reachable via SSH.

---

