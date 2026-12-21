`timescale 1ns/1ps
module probe;
reg clk=0,rst=1,start=0;always #1 clk=~clk;
reg [255:0] world;reg [31:0] x;reg [6:0] ix;wire done;wire [47:0] result;integer f,n=0;
`ifdef CELLS
assemblies dut(clk,rst,start,ix,world,x,done,result);
`else
use_test dut(clk,rst,start,ix,world,x,done,result);
`endif
initial begin
 f=$fopen("test.in","r");repeat(3)@(negedge clk);rst=0;
 while($fscanf(f,"%h %h\n",world,x)==2)begin
 ix=n%128;start=1;@(negedge clk); start=0;while(!done)@(negedge clk);
 if(^result===1'bx)$fatal(1,"unknown byte %0d %h",n,result);
 $display("D %012h",result);n=n+1;
 end
 $display("PASS %0d",n);$finish;end
initial #80000000 $fatal(1,"timeout");
endmodule
