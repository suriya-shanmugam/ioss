resource "helm_release" "keda" {
  name             = "keda"
  repository       = "https://kedacore.github.io/charts"
  chart            = "keda"
  namespace        = "keda"
  create_namespace = true

  depends_on = [
    aws_eks_cluster.main,
    aws_eks_node_group.spot_medium_x86,
  ]
}
