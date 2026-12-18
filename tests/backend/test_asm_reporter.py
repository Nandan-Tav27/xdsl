import pytest

from xdsl.backend.block_throughput_cost_model import MCABlockThroughputCostModel
from xdsl.builder import Builder
from xdsl.dialects import x86, x86_func
from xdsl.dialects.x86.registers import RAX, RDX

x86_reporter = MCABlockThroughputCostModel(
    target="x86_64-unknown-linux-gnu", arch="skylake"
)

needs_mca = pytest.mark.skipif(
    not x86_reporter.is_available(),
    reason="llvm-mca is not installed or cannot analyse the x86 target",
)


@needs_mca
def test_mca_reporter_x86():
    @Builder.implicit_region
    def trivial_x86_func():
        x86_func.RetOp()

    estimated_cost = x86_reporter.estimate_throughput(trivial_x86_func.block)
    assert estimated_cost is not None, (
        "MCA reporter should return a valid cost estimate"
    )


@needs_mca
def test_mca_reporter_x86_add():
    @Builder.implicit_region
    def add_block():
        rax = x86.GetRegisterOp(RAX).result
        rdx = x86.GetRegisterOp(RDX).result
        x86.RS_AddOp(rax, rdx)

    estimated_cost = x86_reporter.estimate_throughput(add_block.block)
    assert estimated_cost is not None, (
        "MCA reporter should return a valid cost estimate"
    )
