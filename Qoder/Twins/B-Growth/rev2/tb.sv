`timescale 1ns/1ps
module tb;
 reg clk=0,reset_n=0,rx=1;wire tx;always #10 clk=~clk;
 localparam C=12;
 twin_b #(.CPB(C)) dut(clk,reset_n,rx,tx);
 integer fd,n;reg [127:0] req;reg [215:0] response;
 task send(input [7:0] v);integer i;begin rx=0;repeat(C)@(negedge clk);for(i=0;i<8;i=i+1)begin rx=v[i];repeat(C)@(negedge clk);end rx=1;repeat(C)@(negedge clk);end endtask
 task receive(output [7:0] v);integer j;begin @(negedge tx);repeat(C/2)@(negedge clk);if(tx!==0)$fatal(1,"start");for(j=0;j<8;j=j+1)begin repeat(C)@(negedge clk);v[j]=tx;end repeat(C)@(negedge clk);if(tx!==1)$fatal(1,"stop");end endtask
 task collect;integer i;reg [7:0] val;begin for(i=0;i<27;i=i+1)begin receive(val);response[i*8+:8]=val;end end endtask
 task transmit;integer j;begin for(j=0;j<16;j=j+1)send(req[j*8+:8]);end endtask
 initial begin #1000000000;$fatal(1,"timeout");end
 initial begin
  fd=$fopen("wire.in","r");if(!fd)$fatal(1,"input");repeat(20)@(negedge clk);reset_n=1;repeat(1800)@(negedge clk);
  req=128'h00010101010101010101010101109669;req[127:120]=8'h22;transmit();repeat(400)@(negedge clk);if(dut.busy||dut.core.live!=0)$fatal(1,"invalid frame accepted");
  n=0;
  while($fscanf(fd,"%h",req)==1)begin
   fork transmit();collect();join
   $display("RX %054h",response);repeat(2*C)@(negedge clk);n=n+1;
  end
  $display("PASS %d",n);$finish;
 end
endmodule
